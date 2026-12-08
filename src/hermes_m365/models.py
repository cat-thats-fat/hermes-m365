"""Finite, strict public vocabulary. No transport or authorization parameters."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal, Union

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    create_model,
    model_validator,
)


def valid_id(value: str) -> str:
    if value in {".", ".."} or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("invalid identifier")
    return value


Id = Annotated[str, Field(min_length=1, max_length=1024), AfterValidator(valid_id)]
Text = Annotated[str, Field(max_length=100000)]
Query = Annotated[str, Field(min_length=1, max_length=500)]
Limit = Annotated[int, Field(ge=1, le=50)]


def instant(value: str) -> str:
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value
    ):
        raise ValueError("RFC3339 instant required")
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if d.tzinfo is None or d.utcoffset() is None:
        raise ValueError("explicit offset required")
    return value


Instant = Annotated[str, AfterValidator(instant)]


def address(value: str) -> str:
    if value.count("@") != 1 or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("invalid address")
    return value


Address = Annotated[str, Field(min_length=3, max_length=320), AfterValidator(address)]
Addresses = Annotated[list[Address], Field(max_length=100)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Window(Strict):
    start: Instant
    end: Instant

    @model_validator(mode="after")
    def window(self) -> Window:
        delta = datetime.fromisoformat(self.end) - datetime.fromisoformat(self.start)
        if delta.total_seconds() <= 0 or delta.total_seconds() > 31 * 86400:
            raise ValueError("invalid time window")
        return self


class Chat(Strict):
    kind: Literal["chat"]
    chat_id: Id


class Channel(Strict):
    kind: Literal["channel"]
    team_id: Id
    channel_id: Id


Target = Annotated[Union[Chat, Channel], Field(discriminator="kind")]

# Per-action models reject irrelevant parameters rather than accepting a bag of optional IDs.
F = dict[str, tuple[Any, Any]]
P: F = {"limit": (Limit, 25), "cursor": (str | None, None)}
READ_FIELDS: dict[str, dict[str, F]] = {
    "mail": {
        "search": {"query": (Query, ...), **P},
        "get": {"message_id": (Id, ...)},
        "attachments": {"message_id": (Id, ...), **P},
        "download_attachment": {"message_id": (Id, ...), "attachment_id": (Id, ...)},
    },
    "calendar": {
        "calendars": P,
        "view": {"calendar_id": (Id, ...), "start": (Instant, ...), "end": (Instant, ...), **P},
        "get": {"calendar_id": (Id, ...), "event_id": (Id, ...)},
        "availability": {
            "addresses": (Annotated[list[Address], Field(min_length=1, max_length=20)], ...),
            "start": (Instant, ...),
            "end": (Instant, ...),
        },
    },
    "sharepoint": {
        "sites": {"query": (Query, ...), **P},
        "drives": {"site_id": (Id, ...), **P},
        "children": {"drive_id": (Id, ...), "folder_id": (Id, ...), **P},
        "search": {"query": (Query, ...), **P},
        "get": {"drive_id": (Id, ...), "item_id": (Id, ...)},
        "download": {"drive_id": (Id, ...), "item_id": (Id, ...)},
    },
    "teams": {
        "teams": P,
        "channels": {"team_id": (Id, ...), **P},
        "chats": P,
        "messages": {"target": (Target, ...), **P},
        "replies": {"team_id": (Id, ...), "channel_id": (Id, ...), "message_id": (Id, ...), **P},
        "get": {"target": (Target, ...), "message_id": (Id, ...)},
        "search": {"query": (Query, ...), **P},
    },
    "todo": {
        "lists": P,
        "tasks": {"list_id": (Id, ...), **P},
        "get": {"list_id": (Id, ...), "task_id": (Id, ...)},
        "search": {"list_id": (Id, ...), "query": (Query, ...), **P},
    },
}


def adapter(models: list[type[BaseModel]], discriminator: str) -> TypeAdapter[Any]:
    union_type: Any = Annotated[Union[tuple(models)], Field(discriminator=discriminator)]
    return TypeAdapter(union_type)


READ: dict[str, TypeAdapter[Any]] = {}
for service, actions in READ_FIELDS.items():
    models = []
    for action, fields in actions.items():
        base = Window if "start" in fields else Strict
        models.append(
            create_model(  # type: ignore[call-overload]
                service.title() + action.title(),
                __base__=base,
                **{"action": (Literal[action], ...), **fields},
            )
        )
    READ[service] = adapter(models, "action")


class MailCreate(Strict):
    operation: Literal["mail.create_draft"]
    subject: Annotated[str, Field(max_length=998)]
    body_text: Text
    to: Addresses = []
    cc: Addresses = []
    bcc: Addresses = []


class MailReply(Strict):
    operation: Literal["mail.reply_draft"]
    message_id: Id
    body_text: Text
    reply_all: bool = False


class MailUpdate(Strict):
    operation: Literal["mail.update_draft"]
    message_id: Id
    subject: Annotated[str, Field(max_length=998)] | None = None
    body_text: Text | None = None
    to: Addresses | None = None
    cc: Addresses | None = None
    bcc: Addresses | None = None

    @model_validator(mode="after")
    def patch(self) -> MailUpdate:
        fields = self.model_fields_set - {"operation", "message_id"}
        if not fields or any(getattr(self, k) is None for k in fields):
            raise ValueError("empty or null patch")
        return self


class Attach(Strict):
    operation: Literal["mail.attach_file"]
    message_id: Id
    source_path: Id
    filename: Id
    content_type: Annotated[str, Field(pattern=r"^[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+$")] = (
        "application/octet-stream"
    )


class CalendarCreate(Window):
    operation: Literal["calendar.create"]
    calendar_id: Id
    subject: Annotated[str, Field(min_length=1, max_length=998)]
    body_text: Text = ""
    display_timezone: str = "America/Vancouver"
    attendees: Addresses = []
    location: Annotated[str, Field(max_length=1000)] = ""
    reminder_minutes: Annotated[int, Field(ge=0, le=40320)] = 15
    online_meeting: bool = False


class CalendarUpdate(Strict):
    operation: Literal["calendar.update"]
    calendar_id: Id
    event_id: Id
    subject: Annotated[str, Field(min_length=1, max_length=998)] | None = None
    start: Instant | None = None
    end: Instant | None = None
    attendees: Addresses | None = None
    location: str | None = None
    reminder_minutes: Annotated[int, Field(ge=0, le=40320)] | None = None

    @model_validator(mode="after")
    def patch(self) -> CalendarUpdate:
        fields = self.model_fields_set - {"operation", "calendar_id", "event_id"}
        if not fields or any(getattr(self, k) is None for k in fields):
            raise ValueError("empty or null patch")
        if ("start" in fields) != ("end" in fields):
            raise ValueError("start and end required together")
        if self.start and self.end:
            Window(start=self.start, end=self.end)
        return self


class CalendarCancel(Strict):
    operation: Literal["calendar.cancel"]
    calendar_id: Id
    event_id: Id
    comment: Annotated[str, Field(max_length=5000)]


class Upload(Strict):
    operation: Literal["sharepoint.upload_new"]
    destination_alias: Id
    source_path: Id
    filename: Id


class TodoCreate(Strict):
    operation: Literal["todo.create"]
    list_id: Id
    title: Annotated[str, Field(min_length=1, max_length=1000)]
    body_text: Text = ""
    due_at: Instant | None = None
    reminder_at: Instant | None = None
    importance: Literal["low", "normal", "high"] = "normal"


class TodoUpdate(Strict):
    operation: Literal["todo.update"]
    list_id: Id
    task_id: Id
    title: Annotated[str, Field(min_length=1, max_length=1000)] | None = None
    body_text: Text | None = None
    due_at: Instant | None = None
    reminder_at: Instant | None = None
    importance: Literal["low", "normal", "high"] | None = None
    status: Literal["notStarted", "completed"] | None = None

    @model_validator(mode="after")
    def patch(self) -> TodoUpdate:
        fields = self.model_fields_set - {"operation", "list_id", "task_id"}
        if not fields or any(getattr(self, k) is None for k in fields - {"due_at", "reminder_at"}):
            raise ValueError("empty or invalid null patch")
        return self


WRITE_MODELS: list[type[BaseModel]] = [
    MailCreate,
    MailReply,
    MailUpdate,
    Attach,
    CalendarCreate,
    CalendarUpdate,
    CalendarCancel,
    Upload,
    TodoCreate,
    TodoUpdate,
]
WRITE = adapter(WRITE_MODELS, "operation")


class Apply(Strict):
    proposal_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class Empty(Strict):
    pass


def parse_read(service: str, args: object) -> BaseModel:
    return READ[service].validate_python(args)  # type: ignore[no-any-return]


def parse_write(args: object) -> BaseModel:
    return WRITE.validate_python(args)  # type: ignore[no-any-return]
