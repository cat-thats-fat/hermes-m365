import httpx
import pytest

from hermes_m365.approval import APPROVE, approved_response, confirm
from hermes_m365.errors import M365Error
from hermes_m365.graph import Graph
from hermes_m365.scopes import check_scopes
from hermes_m365.settings import Settings
from hermes_m365.urls import graph_url, segment, signed_url


@pytest.mark.parametrize(
    "url",
    [
        "http://graph.microsoft.com/v1.0/me",
        "https://graph.microsoft.com.evil/v1.0/me",
        "https://graph.microsoft.com:444/v1.0/me",
        "https://u@graph.microsoft.com/v1.0/me",
        "https://graph.microsoft.com/beta/me",
        "https://graph.microsoft.com/v1.0/me#x",
        "https://graph.microsoft.com/v1.0/%2e%2e/me",
    ],
)
def test_graph_url_origin(url):
    with pytest.raises(M365Error):
        graph_url(url)


def test_ids_are_single_segments():
    assert segment("a/b:+") == "a%2Fb%3A%2B"


def test_approval_shapes():
    for raw in [
        None,
        {},
        "yes",
        {"approved": True},
        {"outcome": "submitted", "responses": [{"status": "answered", "user_response": "yes"}]},
    ]:
        assert not approved_response(raw)
    calls = []

    def dispatch(name, args):
        calls.append((name, args))
        return {
            "outcome": "submitted",
            "responses": [{"status": "answered", "user_response": APPROVE}],
        }

    assert confirm(dispatch, "exact preview")
    assert calls[0][0] == "clarify"
    assert calls[0][1]["questions"][0]["choices"][0] == "Cancel"
    assert not confirm(dispatch, "x" * 12001)


def test_defaults_and_scope_denial():
    assert not Settings().enable_writes
    for scope in ["Mail.Send", "Chat.ReadWrite", "Files.ReadWrite.All", "Directory.ReadWrite.All"]:
        with pytest.raises(M365Error):
            check_scopes(scope)


@pytest.mark.parametrize(
    "values",
    [
        {"sharepoint_hosts": ["*.sharepoint.com"]},
        {"upload_source_roots": ["relative"]},
        {"max_file_bytes": 26214401},
        {"wat": True},
    ],
)
def test_invalid_settings(values):
    with pytest.raises(ValueError):
        Settings.model_validate(values)


def test_graph_retries_and_no_auth_redirect():
    calls = []

    def responder(req):
        calls.append(req)
        return httpx.Response(
            429 if len(calls) < 3 else 200, headers={"Retry-After": "0"}, json={"id": "x"}
        )

    graph = Graph(
        lambda: "synthetic-token", transport=httpx.MockTransport(responder), sleep=lambda _: None
    )
    assert graph.get("/me")["id"] == "x"
    assert len(calls) == 3
    assert all(r.headers["Authorization"] == "Bearer synthetic-token" for r in calls)
    calls.clear()
    graph = Graph(
        lambda: "synthetic-token",
        transport=httpx.MockTransport(
            lambda req: (
                calls.append(req)
                or httpx.Response(302, headers={"Location": "https://evil.invalid/"})
            )
        ),
    )
    with pytest.raises(M365Error):
        graph.get("/me")
    assert len(calls) == 1


def test_no_write_retry_or_payload_leak():
    calls = []

    def responder(req):
        calls.append(req)
        raise httpx.ReadTimeout("Bearer SENTINEL https://evil/?sig=SECRET body")

    graph = Graph(lambda: "synthetic", transport=httpx.MockTransport(responder))
    with pytest.raises(M365Error) as e:
        graph.mutate("POST", "/me/messages", {"subject": "b"})
    assert e.value.code == "outcome_unknown"
    assert "SENTINEL" not in str(e.value)
    assert len(calls) == 1


def test_signed_url_policy():
    assert signed_url("https://tenant.sharepoint.com/a?sig=secret", ["tenant.sharepoint.com"])
    for u in [
        "https://127.0.0.1/a",
        "http://tenant.sharepoint.com/a",
        "https://evil.sharepoint.com/a",
    ]:
        with pytest.raises(M365Error):
            signed_url(u, ["tenant.sharepoint.com"])
