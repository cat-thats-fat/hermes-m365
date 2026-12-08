import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import httpx
import pytest
from pydantic import ValidationError
from test_integration import CLIENT, TENANT, USER, WRITES, Server

from hermes_m365.approval import APPROVE
from hermes_m365.errors import M365Error
from hermes_m365.graph import Graph
from hermes_m365.journal import Journal
from hermes_m365.models import parse_read
from hermes_m365.runtime import Runtime
from hermes_m365.settings import Settings


@pytest.mark.parametrize(
    "bad", ["2026-10-22 10:00:00Z", "2026-W43-4T10:00:00Z", "20261022T100000Z"]
)
def test_timestamp_requires_rfc3339(bad):
    with pytest.raises(ValidationError):
        parse_read(
            "calendar",
            {"action": "view", "calendar_id": "c", "start": bad, "end": "2026-10-23T10:00:00Z"},
        )


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-03-08T01:30:00-08:00", "2026-03-08T03:30:00-07:00"),
        ("2026-11-01T01:30:00-07:00", "2026-11-01T01:30:00-08:00"),
    ],
)
def test_dst_explicit_offset_windows(start, end):
    from hermes_m365.service import utc

    parse_read("calendar", {"action": "view", "calendar_id": "c", "start": start, "end": end})
    assert (
        datetime.fromisoformat(utc(end)["dateTime"])
        - datetime.fromisoformat(utc(start)["dateTime"])
    ).total_seconds() == 3600


def test_atomic_claim_concurrent(tmp_path):
    journal = Journal(tmp_path / "j.sqlite", b"a" * 32, "a")
    pid = journal.save({"synthetic": True})
    with ThreadPoolExecutor(2) as pool:
        result = list(
            pool.map(lambda _: journal.transition(pid, "prepared", "executing"), range(2))
        )
    assert sorted(result) == [False, True]
    journal.close()


def test_success_unparseable_body_is_never_not_applied():
    graph = Graph(
        lambda: "synthetic",
        transport=httpx.MockTransport(lambda _: httpx.Response(201, content=b"not-json")),
    )
    with pytest.raises(M365Error) as e:
        graph.mutate("POST", "/me/messages", {"subject": "test"})
    assert e.value.code == "outcome_unknown"


class PagingServer(Server):
    def __init__(self):
        super().__init__()
        self.next = "https://graph.microsoft.com/v1.0/me/messages?$skiptoken=verbatim%2Btoken"
        self.loop = False

    def __call__(self, req):
        if req.url.path == "/v1.0/me/messages":
            self.calls.append(req)
            return httpx.Response(
                200,
                json={"value": [{"id": "x"}], "@odata.nextLink": self.next}
                if not req.url.params.get("$skiptoken") or self.loop
                else {"value": []},
            )
        return super().__call__(req)


def make(tmp_path, server, **overrides):
    s = Settings(
        tenant_id=TENANT,
        client_id=CLIENT,
        expected_user_id=USER,
        enable_writes=True,
        mail_writes=True,
        calendar_writes=True,
        todo_writes=True,
        **overrides,
    )
    r = Runtime(
        s,
        tmp_path,
        graph=Graph(lambda: "synthetic", transport=httpx.MockTransport(server)),
        key=b"p" * 32,
        dispatch=lambda *_: {
            "outcome": "submitted",
            "responses": [{"status": "answered", "user_response": APPROVE}],
        },
        approval_ready=True,
    )
    return r


def test_cursor_verbatim_and_query_binding(tmp_path):
    server = PagingServer()
    r = make(tmp_path, server)
    a = {"action": "search", "query": "one"}
    try:
        first = json.loads(r.handle("hermes_m365_mail", a))
        cursor = first["next_cursor"]
        assert not first["complete"]
        assert (
            json.loads(r.handle("hermes_m365_mail", {**a, "query": "two", "cursor": cursor}))[
                "error"
            ]["code"]
            == "invalid_input"
        )
        result = json.loads(r.handle("hermes_m365_mail", {**a, "cursor": cursor}))
        assert result["complete"]
        assert "verbatim%2Btoken" in str(server.calls[-1].url)
    finally:
        r.close()


@pytest.mark.parametrize(
    "next_url",
    [
        "https://evil.invalid/v1.0/me/messages?x=1",
        "https://graph.microsoft.com/v1.0/users/other/messages",
        "https://graph.microsoft.com/beta/me/messages",
    ],
)
def test_next_link_rejected(tmp_path, next_url):
    server = PagingServer()
    server.next = next_url
    r = make(tmp_path, server)
    try:
        result = json.loads(r.handle("hermes_m365_mail", {"action": "search", "query": "one"}))
        assert result["error"]["code"] == "unsafe_url"
        assert all(q.url.host == "graph.microsoft.com" for q in server.calls)
    finally:
        r.close()


@pytest.mark.parametrize(
    "operation,override",
    [
        (WRITES[2], {"isDraft": False}),
        (WRITES[4], {"isOrganizer": False}),
        (WRITES[4], {"type": "occurrence"}),
        (WRITES[7], {"isShared": True}),
    ],
)
def test_remote_boundary_denials(tmp_path, operation, override):
    class DenialServer(Server):
        def __call__(self, req):
            response = super().__call__(req)
            if req.url.path in {
                "/v1.0/me/messages/m",
                "/v1.0/me/calendars/c/events/e",
                "/v1.0/me/todo/lists/l",
            }:
                return httpx.Response(200, json={**response.json(), **override})
            return response

    server = DenialServer()
    r = make(tmp_path, server)
    try:
        result = json.loads(r.handle("hermes_m365_prepare_write", operation))
        assert result["error"]["code"] == "unsupported_operation", result
        assert all(q.method == "GET" for q in server.calls)
    finally:
        r.close()


def test_expired_proposal_denies_without_prompt(tmp_path):
    server = Server()
    r = make(tmp_path, server)
    try:
        prepared = json.loads(r.handle("hermes_m365_prepare_write", WRITES[0]))
        pid = prepared["data"]["proposal_id"]
        r.journal.db.execute("UPDATE proposals SET expires=? WHERE id=?", (time.time() - 1, pid))
        r.dispatch = lambda *_: pytest.fail("expired proposal prompted")
        result = json.loads(r.handle("hermes_m365_apply_write", {"proposal_id": pid}))
        assert result["error"]["code"] == "proposal_expired"
        assert all(q.method == "GET" for q in server.calls)
    finally:
        r.close()


def test_wrong_me_before_workload(tmp_path):
    class Wrong(Server):
        def __call__(self, req):
            self.calls.append(req)
            return httpx.Response(200, json={"id": "wrong"})

    server = Wrong()
    r = make(tmp_path, server)
    try:
        result = json.loads(r.handle("hermes_m365_mail", {"action": "get", "message_id": "m"}))
        assert result["error"]["code"] == "account_mismatch"
        assert len(server.calls) == 1 and server.calls[0].url.path == "/v1.0/me"
    finally:
        r.close()
