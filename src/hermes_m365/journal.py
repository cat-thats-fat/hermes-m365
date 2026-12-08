"""Encrypted immutable proposals and durable atomic single-use state transitions."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from threading import RLock
from typing import Any, Concatenate, ParamSpec, TypeVar

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .credentials import private_dir
from .errors import M365Error

P = ParamSpec("P")
R = TypeVar("R")


def serialized(
    method: Callable[Concatenate["Journal", P], R],
) -> Callable[Concatenate["Journal", P], R]:
    @wraps(method)
    def wrapped(self: Journal, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self.lock:
            return method(self, *args, **kwargs)

    return wrapped


class Journal:
    def __init__(self, path: Path, key: bytes, binding: str) -> None:
        self.lock = RLock()
        private_dir(path.parent)
        if path.is_symlink():
            raise M365Error("unsafe_path")
        self.db = sqlite3.connect(path, timeout=10, check_same_thread=False, isolation_level=None)
        path.chmod(0o600)
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY,created REAL,expires REAL,state TEXT,payload BLOB,digest TEXT,result TEXT)"
        )
        # Another connection may still own a live execution. Never rewrite its state.
        # prior() exposes an unfinished execution as outcome_unknown without replay.
        self.db.execute(
            "UPDATE proposals SET payload=NULL WHERE created<?", (time.time() - 7 * 86400,)
        )
        self.aes = AESGCM(key)
        self.binding = binding

    @serialized
    def close(self) -> None:
        self.db.close()

    @serialized
    def save(self, payload: dict[str, Any]) -> str:
        pid = uuid.uuid4().hex
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        nonce = os.urandom(12)
        encrypted = nonce + self.aes.encrypt(nonce, raw, (self.binding + pid).encode())
        now = time.time()
        self.db.execute(
            "INSERT INTO proposals VALUES (?,?,?,?,?,?,?)",
            (pid, now, now + 600, "prepared", encrypted, hashlib.sha256(raw).hexdigest(), None),
        )
        return pid

    @serialized
    def state(self, pid: str) -> str:
        row = self.db.execute("SELECT state FROM proposals WHERE id=?", (pid,)).fetchone()
        if not row:
            raise M365Error("not_found")
        return str(row[0])

    @serialized
    def load(self, pid: str) -> dict[str, Any]:
        row = self.db.execute(
            "SELECT expires,payload,digest FROM proposals WHERE id=?", (pid,)
        ).fetchone()
        if not row:
            raise M365Error("not_found")
        if row[0] < time.time():
            raise M365Error("proposal_expired")
        try:
            blob = bytes(row[1])
            raw = self.aes.decrypt(blob[:12], blob[12:], (self.binding + pid).encode())
            if hashlib.sha256(raw).hexdigest() != row[2]:
                raise ValueError()
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except Exception:
            raise M365Error("proposal_changed") from None

    @serialized
    def transition(self, pid: str, old: str, new: str) -> bool:
        cursor = self.db.execute(
            "UPDATE proposals SET state=? WHERE id=? AND state=?", (new, pid, old)
        )
        return cursor.rowcount == 1

    @serialized
    def finish(
        self, pid: str, state: str, result: dict[str, Any], *, expected: str
    ) -> dict[str, Any]:
        # Result contains only state/resource ID, never remote content.
        cursor = self.db.execute(
            "UPDATE proposals SET state=?,result=?,payload=CASE WHEN ?='verified' THEN NULL ELSE payload END WHERE id=? AND state=?",
            (state, json.dumps(result), state, pid, expected),
        )
        if cursor.rowcount != 1:
            prior = self.prior(pid)
            if prior is not None:
                return prior
            raise M365Error("outcome_unknown")
        return result

    @serialized
    def prior(self, pid: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT state,result FROM proposals WHERE id=?", (pid,)).fetchone()
        if not row:
            raise M365Error("not_found")
        if row[1]:
            return json.loads(row[1])  # type: ignore[no-any-return]
        if row[0] not in {"prepared"}:
            raise M365Error(
                "outcome_unknown"
                if row[0] in {"executing", "outcome_unknown"}
                else "proposal_changed"
            )
        return None

    @serialized
    def clear(self) -> None:
        self.db.execute("DELETE FROM proposals")
        self.db.execute("VACUUM")
