import ipaddress
from urllib.parse import quote, unquote, urlsplit

from .errors import M365Error

BASE = "https://graph.microsoft.com/v1.0"


def segment(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or value in {".", ".."}
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise M365Error("invalid_input")
    return quote(value, safe="")


def graph_url(value: str, collection: str | None = None) -> str:
    u = urlsplit(value)
    try:
        valid = (
            u.scheme == "https"
            and u.hostname == "graph.microsoft.com"
            and u.port in {None, 443}
            and not u.username
            and not u.password
            and not u.fragment
        )
    except ValueError:
        valid = False
    if (
        not valid
        or not u.path.startswith("/v1.0/")
        or "\\" in value
        or any(ord(c) < 32 for c in value)
    ):
        raise M365Error("unsafe_url")
    decoded = unquote(unquote(u.path))
    if any(p in {".", ".."} for p in decoded.split("/")):
        raise M365Error("unsafe_url")
    if collection is not None and u.path != urlsplit(BASE + collection).path:
        raise M365Error("unsafe_url")
    return value


def signed_url(value: str, hosts: list[str]) -> str:
    u = urlsplit(value)
    try:
        if (
            u.scheme != "https"
            or u.hostname not in hosts
            or u.port not in {None, 443}
            or u.username
            or u.password
            or u.fragment
            or "\\" in value
        ):
            raise ValueError()
        try:
            ipaddress.ip_address(u.hostname or "")
        except ValueError:
            pass
        else:
            raise ValueError()
    except ValueError:
        raise M365Error("unsafe_url") from None
    return value
