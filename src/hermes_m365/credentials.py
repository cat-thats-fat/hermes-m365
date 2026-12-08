"""macOS Keychain only. Never falls back to plaintext."""

from __future__ import annotations

import base64
import hashlib
import os
import sys
from pathlib import Path
from typing import Any

from .errors import M365Error
from .settings import Settings


def private_dir(path: Path) -> Path:
    path = path.absolute()
    if any(p.is_symlink() for p in [path, *path.parents]):
        raise M365Error("unsafe_path")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path


def identity(profile: Path, settings: Settings) -> str:
    return hashlib.sha256(
        (
            str(profile.resolve())
            + "/"
            + str(settings.client_id)
            + "/"
            + str(settings.tenant_id)
            + "/"
            + str(settings.expected_user_id)
        ).encode()
    ).hexdigest()


class Credentials:
    def __init__(self, profile: Path, settings: Settings) -> None:
        if sys.platform != "darwin":
            raise M365Error("not_signed_in")
        if not settings.configured():
            raise M365Error("not_configured")
        self.root = private_dir(
            profile / "plugin-data" / "hermes-m365" / identity(profile, settings)
        )
        self.name = identity(profile, settings)

    def persistence(self, kind: str) -> Any:
        from msal_extensions import KeychainPersistence

        try:
            for suffix in [".signal", ".signal.lockfile"]:
                fd = os.open(
                    self.root / (kind + suffix), os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600
                )
                os.close(fd)
            p = KeychainPersistence(
                str(self.root / (kind + ".signal")),
                service_name="hermes-m365-" + kind,
                account_name=self.name,
            )
            return p
        except Exception:
            raise M365Error("not_signed_in") from None

    def cache(self) -> Any:
        from msal_extensions import PersistedTokenCache

        try:
            return PersistedTokenCache(self.persistence("tokens"))
        except Exception:
            raise M365Error("not_signed_in") from None

    def rotate_key(self) -> None:
        from msal_extensions import CrossPlatLock

        try:
            with CrossPlatLock(str(self.root / "key.lock")):
                self.persistence("journal-key").save(base64.b64encode(os.urandom(32)).decode())
        except Exception:
            raise M365Error("not_signed_in") from None

    def key(self) -> bytes:
        from msal_extensions import CrossPlatLock
        from msal_extensions.persistence import PersistenceNotFound

        try:
            with CrossPlatLock(str(self.root / "key.lock")):
                p = self.persistence("journal-key")
                try:
                    key = base64.b64decode(p.load(), validate=True)
                except PersistenceNotFound:
                    key = os.urandom(32)
                    p.save(base64.b64encode(key).decode())
                if len(key) != 32:
                    raise M365Error("not_signed_in")
                for file in self.root.glob("*.signal"):
                    file.chmod(0o600)
                return key
        except Exception:
            raise M365Error("not_signed_in") from None
