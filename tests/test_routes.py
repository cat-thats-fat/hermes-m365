"""Independent literal endpoint assertions against the production adapter runtime."""

import json

import pytest
from test_integration import READS, WRITES

ROUTES = [
    ("GET", "/me/messages"),
    ("GET", "/me/messages/m"),
    ("GET", "/me/messages/m/attachments"),
    ("GET", "/me/calendars"),
    ("GET", "/me/calendars/c/calendarView"),
    ("GET", "/me/calendars/c/events/e"),
    ("POST", "/me/calendar/getSchedule"),
    ("GET", "/sites"),
    ("GET", "/sites/s/drives"),
    ("GET", "/drives/d/items/f/children"),
    ("POST", "/search/query"),
    ("GET", "/drives/d/items/i"),
    ("GET", "/me/joinedTeams"),
    ("GET", "/teams/team/channels"),
    ("GET", "/me/chats"),
    ("GET", "/chats/chat/messages"),
    ("GET", "/teams/team/channels/channel/messages"),
    ("GET", "/teams/team/channels/channel/messages/msg/replies"),
    ("GET", "/chats/chat/messages/msg"),
    ("POST", "/search/query"),
    ("GET", "/me/todo/lists"),
    ("GET", "/me/todo/lists/l/tasks"),
    ("GET", "/me/todo/lists/l/tasks/t"),
    ("GET", "/me/todo/lists/l/tasks"),
]


@pytest.mark.parametrize("read,route", list(zip(READS, ROUTES, strict=True)))
def test_literal_read_routes(runtime, read, route):
    r, server, _ = runtime
    service, args = read
    result = json.loads(r.handle("hermes_m365_" + service, args))
    assert result["ok"], result
    requests = [
        q for q in server.calls if q.method == route[0] and q.url.path == "/v1.0" + route[1]
    ]
    assert len(requests) == 1
    request = requests[0]
    if args["action"] == "search" and service == "mail":
        assert request.url.params["$search"] == '"hello"'
        assert (
            request.url.params["$select"]
            == "id,subject,from,toRecipients,receivedDateTime,bodyPreview,isDraft,webLink,hasAttachments"
        )
    if args["action"] == "search" and service in {"sharepoint", "teams"}:
        body = json.loads(request.content)
        assert body["requests"][0]["entityTypes"] == [
            "driveItem" if service == "sharepoint" else "chatMessage"
        ]
        assert body["requests"][0]["query"] == {"queryString": args["query"]}
        if service == "teams":
            assert body["requests"][0]["enableTopResults"] is True
    if service == "calendar" and args["action"] == "availability":
        assert json.loads(request.content) == {
            "schedules": ["other@example.invalid"],
            "startTime": {"dateTime": "2026-10-22T10:00:00", "timeZone": "UTC"},
            "endTime": {"dateTime": "2026-10-23T10:00:00", "timeZone": "UTC"},
            "availabilityViewInterval": 30,
        }
    if service == "todo" and args["action"] == "search":
        assert "$search" not in request.url.params


@pytest.mark.parametrize(
    "proposal,route",
    list(
        zip(
            WRITES,
            [
                ("POST", "/me/messages"),
                ("POST", "/me/messages/m/createReply"),
                ("PATCH", "/me/messages/m"),
                ("POST", "/me/calendars/c/events"),
                ("PATCH", "/me/calendars/c/events/e"),
                ("POST", "/me/events/e/cancel"),
                ("POST", "/me/todo/lists/l/tasks"),
                ("PATCH", "/me/todo/lists/l/tasks/t"),
            ],
            strict=True,
        )
    ),
)
def test_literal_write_payloads(runtime, proposal, route):
    r, server, _ = runtime
    prepared = json.loads(r.handle("hermes_m365_prepare_write", proposal))
    result = json.loads(
        r.handle("hermes_m365_apply_write", {"proposal_id": prepared["data"]["proposal_id"]})
    )
    assert result["data"]["state"] == "verified"
    requests = [q for q in server.calls if q.method != "GET"]
    assert len(requests) == 1
    request = requests[0]
    assert (request.method, request.url.path) == (route[0], "/v1.0" + route[1])
    body = json.loads(request.content)
    op = proposal["operation"]
    if op == "mail.create_draft":
        assert body == {
            "subject": "new",
            "body": {"contentType": "Text", "content": "full synthetic body"},
            "toRecipients": [{"emailAddress": {"address": "other@example.invalid"}}],
            "ccRecipients": [],
            "bccRecipients": [],
        }
    elif op == "mail.reply_draft":
        assert body == {"comment": "reply synthetic"}
    elif op in {"mail.update_draft", "calendar.update"}:
        assert body == {"subject": "changed"}
    elif op == "calendar.cancel":
        assert body == {"comment": "cancel synthetic"}
    elif op == "calendar.create":
        assert body["start"] == {"dateTime": "2026-10-22T17:00:00", "timeZone": "UTC"}
        assert body["end"] == {"dateTime": "2026-10-22T18:00:00", "timeZone": "UTC"}
        assert body["transactionId"] in prepared["data"]["preview"]
        assert body["isOnlineMeeting"] is False
    elif op == "todo.create":
        assert body == {
            "title": "new task",
            "importance": "normal",
            "status": "notStarted",
            "body": {"contentType": "html", "content": "<p>&lt;escaped&gt;</p>"},
            "dueDateTime": None,
            "reminderDateTime": None,
            "isReminderOn": False,
        }
    elif op == "todo.update":
        assert body == {"status": "completed"}


def test_configuration_changed_after_human_denies(runtime):
    r, server, _ = runtime
    prepared = json.loads(r.handle("hermes_m365_prepare_write", WRITES[0]))
    r.current_settings = lambda: r.settings.model_copy(update={"display_timezone": "UTC"})
    r.dispatch = lambda *_: pytest.fail("changed configuration must not prompt")
    result = json.loads(
        r.handle("hermes_m365_apply_write", {"proposal_id": prepared["data"]["proposal_id"]})
    )
    assert result["error"]["code"] == "proposal_changed"
    assert all(q.method == "GET" for q in server.calls)
