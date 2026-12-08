import pytest
from pydantic import ValidationError

from hermes_m365.models import parse_read, parse_write


@pytest.mark.parametrize(
    "service,args",
    [
        ("mail", {"action": "get", "message_id": "x", "url": "https://evil"}),
        ("teams", {"action": "send", "chat_id": "x"}),
        ("todo", {"action": "get", "list_id": "x", "task_id": "t", "approved": True}),
    ],
)
def test_unknown_fields_rejected(service, args):
    with pytest.raises(ValidationError):
        parse_read(service, args)


@pytest.mark.parametrize(
    "args",
    [
        {"operation": "mail.send", "message_id": "x"},
        {"operation": "mail.create_draft", "subject": "x", "body_text": "b", "approved": True},
        {
            "operation": "calendar.create",
            "calendar_id": "c",
            "subject": "x",
            "body_text": "b",
            "start": "2026-10-22T10:00:00",
            "end": "2026-10-22T11:00:00Z",
        },
        {"operation": "todo.update", "list_id": "l", "task_id": "t", "status": "deleted"},
    ],
)
def test_write_boundary(args):
    with pytest.raises(ValidationError):
        parse_write(args)


def test_omitted_patch_fields():
    m = parse_write({"operation": "todo.update", "list_id": "l", "task_id": "t", "due_at": None})
    assert "due_at" in m.model_fields_set
    assert "reminder_at" not in m.model_fields_set
