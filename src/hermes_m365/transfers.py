from __future__ import annotations

import hashlib
import os
import stat
import time
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx

from .credentials import private_dir
from .errors import M365Error
from .graph import Graph
from .logging_policy import PrivateClient
from .settings import Settings
from .urls import BASE, graph_url, signed_url

CHUNK = 3276800


def filename(value: str) -> str:
    if (
        not value
        or value in {".", ".."}
        or any(c in value for c in "/\\:")
        or any(ord(c) < 32 for c in value)
        or len(value) > 255
    ):
        raise M365Error("unsafe_path")
    return value


class Transfers:
    def __init__(
        self, settings: Settings, state: Path, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.settings = settings
        self.state = state
        staged = state / "staged"
        if staged.is_symlink():
            raise M365Error("unsafe_path")
        if staged.is_dir():
            for path in staged.iterdir():
                if (
                    not path.is_symlink()
                    and path.is_file()
                    and path.stat().st_mtime < time.time() - 7 * 86400
                ):
                    path.unlink()
        self.client = PrivateClient(
            transport=transport, follow_redirects=False, trust_env=False, timeout=30
        )

    def close(self) -> None:
        self.client.close()

    def artifact(self, chunks: Iterable[bytes], mime: str) -> dict[str, Any]:
        if not self.settings.artifact_root:
            raise M365Error("not_configured")
        directory = private_dir(Path(self.settings.artifact_root))
        path = directory / uuid.uuid4().hex
        count = 0
        digest = hashlib.sha256()
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as file:
                for chunk in chunks:
                    count += len(chunk)
                    if count > self.settings.max_file_bytes:
                        raise M365Error("file_too_large")
                    file.write(chunk)
                    digest.update(chunk)
                file.flush()
                os.fsync(file.fileno())
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return {
            "path": str(path),
            "mime_type": mime,
            "byte_count": count,
            "sha256": digest.hexdigest(),
        }

    def stage(self, source: str, name: str) -> dict[str, Any]:
        filename(name)
        path = Path(source)
        if not path.is_absolute() or any(p.is_symlink() for p in [path, *path.parents]):
            raise M365Error("unsafe_path")
        resolved = path.resolve()
        if not any(
            resolved.is_relative_to(Path(root).resolve())
            for root in self.settings.upload_source_roots
        ):
            raise M365Error("unsafe_path")
        directory = private_dir(self.state / "staged")
        target = directory / uuid.uuid4().hex
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        count = 0
        digest = hashlib.sha256()
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise M365Error("unsafe_path")
            with os.fdopen(fd, "rb") as src, open(target, "xb") as dst:
                target.chmod(0o600)
                while chunk := src.read(65536):
                    count += len(chunk)
                    if count > self.settings.max_file_bytes:
                        raise M365Error("file_too_large")
                    dst.write(chunk)
                    digest.update(chunk)
                dst.flush()
                os.fsync(dst.fileno())
        except Exception:
            target.unlink(missing_ok=True)
            raise
        if not count:
            target.unlink()
            raise M365Error("unsupported_operation")
        return {
            "stage_id": target.name,
            "filename": name,
            "size": count,
            "sha256": digest.hexdigest(),
        }

    def staged_bytes(self, staged: dict[str, Any]) -> bytes:
        name = filename(staged["stage_id"])
        path = self.state / "staged" / name
        if path.is_symlink():
            raise M365Error("unsafe_path")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as file:
            data = file.read(self.settings.max_file_bytes + 1)
        if len(data) != staged["size"] or hashlib.sha256(data).hexdigest() != staged["sha256"]:
            raise M365Error("proposal_changed")
        return data

    def discard(self, staged: dict[str, Any]) -> None:
        (self.state / "staged" / filename(staged["stage_id"])).unlink(missing_ok=True)

    def download(self, graph: Graph, path: str) -> dict[str, Any]:
        if not self.settings.artifact_root:
            raise M365Error("not_configured")
        try:
            with graph.client.stream(
                "GET", graph_url(BASE + path), headers={"Authorization": "Bearer " + graph.token()}
            ) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = signed_url(
                        response.headers.get("Location", ""), self.settings.sharepoint_hosts
                    )
                elif response.status_code == 200:
                    return self.artifact(
                        response.iter_bytes(),
                        response.headers.get("Content-Type", "application/octet-stream"),
                    )
                else:
                    raise M365Error(
                        "permission_denied"
                        if response.status_code == 403
                        else "verification_failed"
                    )
            with self.client.stream("GET", location) as response:
                if response.status_code != 200:
                    raise M365Error("verification_failed")
                return self.artifact(
                    response.iter_bytes(),
                    response.headers.get("Content-Type", "application/octet-stream"),
                )
        except httpx.HTTPError:
            raise M365Error("verification_failed") from None

    def upload(self, url: str, staged: dict[str, Any]) -> dict[str, Any]:
        signed_url(url, self.settings.sharepoint_hosts)
        data = self.staged_bytes(staged)
        result: dict[str, Any] = {}
        for start in range(0, len(data), CHUNK):
            end = min(start + CHUNK, len(data))
            try:
                response = self.client.put(
                    url,
                    content=data[start:end],
                    headers={
                        "Content-Length": str(end - start),
                        "Content-Range": f"bytes {start}-{end - 1}/{len(data)}",
                    },
                )
            except httpx.HTTPError:
                raise M365Error("outcome_unknown") from None
            if response.status_code not in {200, 201, 202}:
                raise M365Error("conflict" if response.status_code == 409 else "outcome_unknown")
            try:
                result = Graph.json(response)
            except M365Error:
                # A successful PUT may already have committed the file.
                raise M365Error("outcome_unknown") from None
            if end < len(data) and (
                response.status_code != 202 or result.get("nextExpectedRanges") != [f"{end}-"]
            ):
                raise M365Error("outcome_unknown")
            if end == len(data):
                if response.status_code not in {200, 201}:
                    raise M365Error("outcome_unknown")
                if not isinstance(result.get("id"), str) or not result["id"]:
                    raise M365Error("outcome_unknown")
        return result
