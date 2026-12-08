"""Stable, non-payload-bearing public errors."""

from typing import Any


class M365Error(Exception):
    def __init__(
        self, code: str, retryable: bool = False, *, request_id: str | None = None
    ) -> None:
        self.code = code
        self.request_id = request_id
        self.retryable = retryable
        super().__init__(code)

    def result(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.code.replace("_", " "),
                "retryable": self.retryable,
            },
            "request_id": self.request_id,
        }
