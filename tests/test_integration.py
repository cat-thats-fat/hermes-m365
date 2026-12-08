"""Synthetic Graph server; exercises production runtime, services and coordinator."""

import json

import httpx
import pytest

from hermes_m365.approval import APPROVE
from hermes_m365.graph import Graph
from hermes_m365.runtime import Runtime
from hermes_m365.settings import Settings

TENANT = "11111111-1111-1111-1111-111111111111"
USER = "22222222-2222-2222-2222-222222222222"
CLIENT = "33333333-3333-3333-3333-333333333333"
ME = {"id": USER, "mail": "self@example.invalid", "userPrincipalName": "self@example.invalid"}
ADDR = {"emailAddress": {"address": "other@example.invalid"}}
MAIL = {
    "id": "m",
    "isDraft": True,
    "changeKey": "v1",
    "subject": "old",
    "body": {"contentType": "html", "content": "<p>old</p><script>EVIL</script>"},
    "from": ADDR,
    "toRecipients": [ADDR],
    "ccRecipients": [],
    "bccRecipients": [],
}
EVENT = {
    "id": "e",
    "isOrganizer": True,
    "type": "singleInstance",
    "changeKey": "v1",
    "attendees": [{"emailAddress": {"address": "other@example.invalid"}, "type": "required"}],
    "subject": "old",
    "body": {"contentType": "text", "content": "keep online blob"},
}
TASK = {
    "id": "t",
    "title": "old",
    "status": "notStarted",
    "@odata.etag": "v1",
    "body": {"contentType": "html", "content": "old"},
}


class Server:
    def __init__(self):
        self.calls = []
        self.items = {}
        self.revision = "v1"
        self.fail_write = False
        self.fail_readback = False

    def __call__(self, req):
        self.calls.append(req)
        path = req.url.path.removeprefix("/v1.0")
        if req.method in {"POST", "PATCH", "PUT"} and path not in {
            "/search/query",
            "/me/calendar/getSchedule",
        }:
            if self.fail_write:
                raise httpx.ReadTimeout("synthetic unknown")
            payload = json.loads(req.content) if req.content else {}
            item = {"id": "new", **payload}
            if "/messages" in path:
                item = {**MAIL, **item, "isDraft": True}
            if "/events" in path:
                item = {**EVENT, **item}
            if "/tasks" in path:
                item = {**TASK, **item}
            if req.method == "PATCH":
                item["id"] = path.rsplit("/", 1)[-1]
            if path.endswith("/cancel"):
                self.items["/me/calendars/c/events/e"] = {**EVENT, "isCancelled": True}
                return httpx.Response(202)
            if path.endswith("/createReply") or path.endswith("/createReplyAll"):
                item["body"] = {"contentType": "text", "content": payload["comment"]}
            target = path if req.method == "PATCH" else path + "/new"
            if "/createReply" in path:
                target = "/me/messages/new"
            self.items[target] = item
            return httpx.Response(200 if req.method == "PATCH" else 201, json=item)
        if path == "/me":
            return httpx.Response(200, json=ME)
        if path in self.items:
            if self.fail_readback:
                return httpx.Response(403)
            return httpx.Response(200, json=self.items[path])
        if path == "/me/calendars/c":
            return httpx.Response(
                200, json={"id": "c", "canEdit": True, "owner": {"address": ME["mail"]}}
            )
        if path == "/me/messages/m":
            return httpx.Response(200, json={**MAIL, "changeKey": self.revision})
        if path == "/me/calendars/c/events/e":
            return httpx.Response(200, json={**EVENT, "changeKey": self.revision})
        if path == "/me/todo/lists/l":
            return httpx.Response(200, json={"id": "l", "isOwner": True, "isShared": False})
        if path == "/me/todo/lists/l/tasks/t":
            return httpx.Response(200, json={**TASK, "@odata.etag": self.revision})
        if path == "/drives/d":
            return httpx.Response(200, json={"id": "d", "driveType": "documentLibrary"})
        if path == "/sites/s/drives":
            return httpx.Response(
                200, json={"value": [{"id": "d", "driveType": "documentLibrary"}]}
            )
        if path == "/drives/d/items/f":
            return httpx.Response(200, json={"id": "f", "folder": {}, "eTag": self.revision})
        if path == "/drives/d/items/i":
            return httpx.Response(
                200, json={"id": "i", "file": {}, "name": "test.txt", "size": 3, "eTag": "v1"}
            )
        if path == "/search/query":
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "hitsContainers": [
                                {
                                    "hits": [
                                        {
                                            "hitId": "index-hit",
                                            "resource": {
                                                "id": "i",
                                                "parentReference": {"driveId": "d", "siteId": "s"},
                                                "chatId": "chat",
                                            },
                                            "summary": "snippet",
                                        }
                                    ],
                                    "moreResultsAvailable": False,
                                }
                            ]
                        }
                    ]
                },
            )
        if path == "/me/calendar/getSchedule":
            return httpx.Response(200, json={"value": []})
        if path.endswith("/messages/msg"):
            return httpx.Response(
                200,
                json={
                    "id": "msg",
                    "body": {"contentType": "html", "content": "<p>safe</p><script>EVIL</script>"},
                },
            )
        return httpx.Response(
            200,
            json={
                "value": [
                    {
                        "id": "item",
                        "title": "Find me",
                        "body": {"contentType": "html", "content": "<p>synthetic</p>"},
                    }
                ]
            },
        )


@pytest.fixture
def runtime(tmp_path):
    server = Server()
    s = Settings(
        tenant_id=TENANT,
        client_id=CLIENT,
        expected_user_id=USER,
        enable_writes=True,
        mail_writes=True,
        calendar_writes=True,
        todo_writes=True,
        sharepoint_writes=True,
    )
    prompts = []

    def dispatch(name, args):
        prompts.append((name, args))
        return {
            "outcome": "submitted",
            "responses": [{"status": "answered", "user_response": APPROVE}],
        }

    g = Graph(lambda: "synthetic", transport=httpx.MockTransport(server), sleep=lambda _: None)
    r = Runtime(s, tmp_path, graph=g, key=b"k" * 32, dispatch=dispatch, approval_ready=True)
    yield r, server, prompts
    r.close()


READS = [
    ("mail", {"action": "search", "query": "hello"}),
    ("mail", {"action": "get", "message_id": "m"}),
    ("mail", {"action": "attachments", "message_id": "m"}),
    ("calendar", {"action": "calendars"}),
    (
        "calendar",
        {
            "action": "view",
            "calendar_id": "c",
            "start": "2026-10-22T10:00:00Z",
            "end": "2026-10-23T10:00:00Z",
        },
    ),
    ("calendar", {"action": "get", "calendar_id": "c", "event_id": "e"}),
    (
        "calendar",
        {
            "action": "availability",
            "addresses": ["other@example.invalid"],
            "start": "2026-10-22T10:00:00Z",
            "end": "2026-10-23T10:00:00Z",
        },
    ),
    ("sharepoint", {"action": "sites", "query": "test"}),
    ("sharepoint", {"action": "drives", "site_id": "s"}),
    ("sharepoint", {"action": "children", "drive_id": "d", "folder_id": "f"}),
    ("sharepoint", {"action": "search", "query": "test"}),
    ("sharepoint", {"action": "get", "drive_id": "d", "item_id": "i"}),
    ("teams", {"action": "teams"}),
    ("teams", {"action": "channels", "team_id": "team"}),
    ("teams", {"action": "chats"}),
    ("teams", {"action": "messages", "target": {"kind": "chat", "chat_id": "chat"}}),
    (
        "teams",
        {
            "action": "messages",
            "target": {"kind": "channel", "team_id": "team", "channel_id": "channel"},
        },
    ),
    (
        "teams",
        {"action": "replies", "team_id": "team", "channel_id": "channel", "message_id": "msg"},
    ),
    (
        "teams",
        {"action": "get", "target": {"kind": "chat", "chat_id": "chat"}, "message_id": "msg"},
    ),
    ("teams", {"action": "search", "query": "hi"}),
    ("todo", {"action": "lists"}),
    ("todo", {"action": "tasks", "list_id": "l"}),
    ("todo", {"action": "get", "list_id": "l", "task_id": "t"}),
    ("todo", {"action": "search", "list_id": "l", "query": "find"}),
]


@pytest.mark.parametrize("service,args", READS)
def test_all_reads_use_runtime(runtime, service, args):
    r, server, _ = runtime
    result = json.loads(r.handle("hermes_m365_" + service, args))
    assert result["ok"], result
    assert server.calls
    assert all(
        req.method == "GET"
        or req.url.path in {"/v1.0/search/query", "/v1.0/me/calendar/getSchedule"}
        for req in server.calls
    )
    assert "EVIL" not in json.dumps(result)
    assert result["source"]["workload"] == service


WRITES = [
    {
        "operation": "mail.create_draft",
        "subject": "new",
        "body_text": "full synthetic body",
        "to": ["other@example.invalid"],
    },
    {"operation": "mail.reply_draft", "message_id": "m", "body_text": "reply synthetic"},
    {"operation": "mail.update_draft", "message_id": "m", "subject": "changed"},
    {
        "operation": "calendar.create",
        "calendar_id": "c",
        "subject": "new meeting",
        "start": "2026-10-22T10:00:00-07:00",
        "end": "2026-10-22T11:00:00-07:00",
        "attendees": ["other@example.invalid"],
    },
    {"operation": "calendar.update", "calendar_id": "c", "event_id": "e", "subject": "changed"},
    {
        "operation": "calendar.cancel",
        "calendar_id": "c",
        "event_id": "e",
        "comment": "cancel synthetic",
    },
    {"operation": "todo.create", "list_id": "l", "title": "new task", "body_text": "<escaped>"},
    {"operation": "todo.update", "list_id": "l", "task_id": "t", "status": "completed"},
]


@pytest.mark.parametrize("proposal", WRITES)
def test_all_writes_prepare_approve_once_readback(runtime, proposal):
    r, server, prompts = runtime
    prepared = json.loads(r.handle("hermes_m365_prepare_write", proposal))
    assert prepared["ok"], prepared
    assert all(q.method == "GET" for q in server.calls)
    pid = prepared["data"]["proposal_id"]
    result = json.loads(r.handle("hermes_m365_apply_write", {"proposal_id": pid}))
    assert result["ok"], result
    assert result["data"]["state"] == "verified", result
    assert prompts[0][0] == "clarify"
    if proposal["operation"].startswith("calendar."):
        assert (
            "may send invitations/updates/cancellations"
            in prompts[0][1]["questions"][0]["question"]
        )
    count = len(server.calls)
    assert json.loads(r.handle("hermes_m365_apply_write", {"proposal_id": pid})) == result
    assert len(server.calls) == count
    assert not any("send" in q.url.path.casefold() for q in server.calls)


def test_host_gate_is_fail_closed(runtime):
    r, server, prompts = runtime
    r.approval_ready = False
    prepared = json.loads(r.handle("hermes_m365_prepare_write", WRITES[0]))
    result = json.loads(
        r.handle("hermes_m365_apply_write", {"proposal_id": prepared["data"]["proposal_id"]})
    )
    assert result["error"]["code"] == "approval_unavailable"
    assert not prompts
    assert all(q.method == "GET" for q in server.calls)


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("deny", "approval_denied"),
        ("changed", "proposal_changed"),
        ("timeout", "outcome_unknown"),
        ("readback", "applied_unverified"),
    ],
)
def test_denial_race_and_uncertain_outcomes(runtime, mode, expected):
    r, server, prompts = runtime
    prepared = json.loads(r.handle("hermes_m365_prepare_write", WRITES[2]))
    pid = prepared["data"]["proposal_id"]
    if mode == "deny":
        r.dispatch = lambda *_: {"outcome": "cancelled"}
    if mode == "changed":

        def dispatch(*args):
            server.revision = "v2"
            return {
                "outcome": "submitted",
                "responses": [{"status": "answered", "user_response": APPROVE}],
            }

        r.dispatch = dispatch
    if mode == "timeout":
        server.fail_write = True
    if mode == "readback":
        server.fail_readback = True
    result = json.loads(r.handle("hermes_m365_apply_write", {"proposal_id": pid}))
    if mode == "readback":
        assert result["data"]["state"] == expected
    else:
        assert result["error"]["code"] == expected, result
    writes = [q for q in server.calls if q.method != "GET"]
    assert len(writes) == (1 if mode in {"timeout", "readback"} else 0)
    before = len(server.calls)
    r.handle("hermes_m365_apply_write", {"proposal_id": pid})
    assert len(server.calls) == before
