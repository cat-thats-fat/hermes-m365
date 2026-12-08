import base64
import json
import os
import time
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import M365Error


class Cursors:
    def __init__(self, key: bytes, binding: str) -> None:
        self.aes = AESGCM(key)
        self.binding = binding

    def encode(self, query: str, state: dict[str, Any]) -> str:
        nonce = os.urandom(12)
        raw = json.dumps({"expires": time.time() + 600, "state": state}).encode()
        return base64.urlsafe_b64encode(
            nonce + self.aes.encrypt(nonce, raw, (self.binding + query).encode())
        ).decode()

    def decode(self, token: str, query: str) -> dict[str, Any]:
        try:
            if len(token) > 20000:
                raise ValueError()
            raw = base64.b64decode(token, altchars=b"-_", validate=True)
            value = json.loads(
                self.aes.decrypt(raw[:12], raw[12:], (self.binding + query).encode())
            )
            if value["expires"] < time.time() or not isinstance(value["state"], dict):
                raise ValueError()
            return value["state"]
        except Exception:
            raise M365Error("invalid_input") from None
