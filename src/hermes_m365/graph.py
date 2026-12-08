"""Bounded Graph transport, with no automatic mutation retries or redirects."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .errors import M365Error
from .logging_policy import PrivateClient
from .urls import BASE, graph_url


class Graph:
    def __init__(
        self,
        token: Callable[[], str],
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.token = token
        self.request_id: str | None = None
        self.client = PrivateClient(
            transport=transport, follow_redirects=False, trust_env=False, timeout=30
        )
        self.sleep = sleep

    def close(self) -> None:
        self.client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        read: bool = True,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        url = graph_url(path if path.startswith("https://") else BASE + path)
        if read and method not in {"GET", "POST"}:
            raise M365Error("unsupported_operation")
        if read and method == "POST" and path not in {"/search/query", "/me/calendar/getSchedule"}:
            raise M365Error("unsupported_operation")
        if not read and method not in {"POST", "PATCH"}:
            raise M365Error("unsupported_operation")
        spent = 0.0
        for attempt in range(3):
            try:
                with self.client.stream(
                    method,
                    url,
                    params=params,
                    json=payload,
                    headers={
                        "Authorization": "Bearer " + self.token(),
                        "Prefer": 'outlook.timezone="UTC"',
                        **(headers or {}),
                    },
                ) as response:
                    size = 0
                    chunks = []
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > 8 * 1024 * 1024:
                            raise M365Error("verification_failed" if read else "outcome_unknown")
                        chunks.append(chunk)
                    result = httpx.Response(
                        response.status_code, headers=response.headers, content=b"".join(chunks)
                    )
            except httpx.HTTPError:
                raise M365Error("verification_failed" if read else "outcome_unknown") from None
            raw_id = result.headers.get("request-id", "")
            self.request_id = raw_id if re.fullmatch(r"[0-9a-fA-F-]{1,128}", raw_id) else None
            status = result.status_code
            if 200 <= status < 300:
                return result
            if read and status in {429, 503} and attempt < 2:
                delay = self.retry_after(result.headers.get("Retry-After", "1"))
                if spent + delay <= 30:
                    spent += delay
                    self.sleep(delay)
                    continue
            codes = {
                401: "not_signed_in",
                403: "permission_denied",
                404: "not_found",
                409: "conflict",
                412: "conflict",
                429: "throttled",
            }
            if status >= 500 and not read:
                raise M365Error("outcome_unknown")
            raise M365Error(
                codes.get(status, "unsafe_url" if 300 <= status < 400 else "verification_failed"),
                status == 429 and read,
                request_id=self.request_id,
            )
        raise M365Error("throttled", True)

    @staticmethod
    def retry_after(raw: str) -> float:
        try:
            return max(0, float(int(raw)))
        except ValueError:
            try:
                return max(
                    0, (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds()
                )
            except (ValueError, TypeError, OverflowError):
                return 31

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.json(self.request("GET", path, params=params))

    def post_read(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self.json(self.request("POST", path, payload=payload))

    def mutate(
        self, method: str, path: str, payload: dict[str, Any], headers: dict[str, str] | None = None
    ) -> dict[str, Any]:
        response = self.request(method, path, payload=payload, read=False, headers=headers)
        try:
            return self.json(response)
        except M365Error:
            raise M365Error("outcome_unknown") from None

    @staticmethod
    def json(response: httpx.Response) -> dict[str, Any]:
        if not response.content:
            return {}
        try:
            value = response.json()
        except ValueError:
            raise M365Error("verification_failed") from None
        if not isinstance(value, dict):
            raise M365Error("verification_failed")
        return value
