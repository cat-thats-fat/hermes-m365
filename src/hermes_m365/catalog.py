"""Single finite registry used by schemas, registration, manifest and contract checks."""

from typing import Any

from .models import READ, WRITE, Apply, Empty
from .settings import Settings

VERSION = "0.1.0"
DESCRIPTIONS = {
    "status": "Offline configuration and capability status; never returns tokens.",
    "mail": "Read/search own mailbox and download file attachments. No sending or arbitrary mailbox writes.",
    "calendar": "Own calendar reads, bounded calendarView and read-only availability. Calendar writes can notify attendees and require individual human approval.",
    "sharepoint": "Permission-trimmed SharePoint document-library discovery, indexed search and downloads to approved artifact root.",
    "teams": "Read-only joined teams, channels, chats, root messages, replies and indexed search. Never post or send.",
    "todo": "Read/search own nonshared lists and tasks. No list creation/deletion or shared access.",
    "prepare_write": "Validate and save an encrypted exact proposal; prerequisite reads only. No remote mutation. Mail drafts only; calendar invitations/updates/cancellation may notify people; new-file uploads to approved aliases only; own task changes. Does not grant approval.",
    "apply_write": "Apply an immutable proposal_id only after direct human confirmation. Currently host-gated unavailable pending supported Desktop confirmation. Never accepts model-supplied consent.",
}


def schemas() -> dict[str, dict[str, Any]]:
    result = {}
    for suffix, description in DESCRIPTIONS.items():
        if suffix in READ:
            parameters = READ[suffix].json_schema()
        elif suffix == "prepare_write":
            parameters = WRITE.json_schema()
        else:
            parameters = (Apply if suffix == "apply_write" else Empty).model_json_schema()
        result["hermes_m365_" + suffix] = {
            "name": "hermes_m365_" + suffix,
            "description": description,
            "parameters": {"type": "object", **parameters},
        }
    return result


def manifest() -> dict[str, Any]:
    config = {}
    for key, schema in Settings.model_json_schema()["properties"].items():
        choices = schema.get("anyOf", [schema])
        kind = next((c.get("type") for c in choices if c.get("type") != "null"), "str")
        config[key] = {
            "type": {
                "string": "str",
                "integer": "int",
                "boolean": "bool",
                "array": "list",
                "object": "dict",
            }.get(kind, "str"),
            "description": schema.get("description", key.replace("_", " ")),
        }
        if "default" in schema and schema["default"] is not None:
            config[key]["default"] = schema["default"]
    return {
        "name": "hermes-m365",
        "version": VERSION,
        "description": "Declan Hermes 365 — native delegated M365 reads and individually approved changes; remote writes host-gated off.",
        "manifest_version": 2,
        "license": "MIT",
        "provides_tools": list(schemas()),
        "provides_hooks": [],
        "python_dependencies": ["hermes-m365==" + VERSION],
        "config_schema": config,
    }
