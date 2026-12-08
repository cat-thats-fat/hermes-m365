"""Drop dependency wire traces only during this connector's calls, in this context.

httpx INFO logs full signed URLs; httpcore DEBUG can log authorization headers.
Never globally disable host logging or replace Hermes functions.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

_active: ContextVar[bool] = ContextVar("hermes_m365_private_transport", default=False)


class PrivateTransportFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _active.get()


_filter = PrivateTransportFilter()


@contextmanager
def private_transport_logs() -> Iterator[None]:
    names = {
        "httpx",
        "httpcore.connection",
        "httpcore.http11",
        "httpcore.http2",
        "urllib3.connectionpool",
    }
    names.update(
        name
        for name in logging.root.manager.loggerDict
        if name.startswith(("msal", "httpcore", "urllib3", "requests"))
    )
    for name in names:
        logger = logging.getLogger(name)
        if _filter not in logger.filters:
            logger.addFilter(_filter)
    token = _active.set(True)
    try:
        yield
    finally:
        _active.reset(token)


class PrivateClient(httpx.Client):
    def send(
        self, request: httpx.Request, *, stream: bool = False, **kwargs: Any
    ) -> httpx.Response:
        with private_transport_logs():
            return super().send(request, stream=stream, **kwargs)
