"""Only remote mutation entry point: immutable prepare -> human -> revalidate -> once."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .approval import Dispatch, confirm
from .content import clean, text
from .errors import M365Error
from .graph import Graph
from .journal import Journal
from .service import Json, digest, emails
from .settings import Settings
from .transfers import Transfers
from .urls import segment


def matching(actual: Any, expected: Any, key: str = "") -> bool:
    if key in {"toRecipients", "ccRecipients", "bccRecipients", "attendees"}:
        return sorted(v.casefold() for v in emails(actual or [])) == sorted(
            v.casefold() for v in emails(expected or [])
        )
    if key in {"start", "end", "dueDateTime", "reminderDateTime"} and actual and expected:

        def dt(value: Json) -> datetime:
            raw = value["dateTime"]
            d = datetime.fromisoformat(raw)
            return (
                d.replace(tzinfo=ZoneInfo(value.get("timeZone", "UTC"))) if d.tzinfo is None else d
            )

        try:
            return dt(actual) == dt(expected)
        except (ValueError, KeyError):
            return False
    if key == "body" and actual and expected:
        return bool(
            text(
                actual.get("content", ""), str(actual.get("contentType", "")).casefold() == "html"
            )["text"]
            == text(
                expected.get("content", ""),
                str(expected.get("contentType", "")).casefold() == "html",
            )["text"]
        )
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            matching(actual.get(k), v, k) for k, v in expected.items()
        )
    return bool(actual == expected)


def preview(args: Json, plan: Json, settings: Settings) -> str:
    times = []
    zone = ZoneInfo(args.get("display_timezone", settings.display_timezone))
    for key in ["start", "end", "due_at", "reminder_at"]:
        if args.get(key):
            d = datetime.fromisoformat(args[key])
            times.append(
                f"{key}: {d.astimezone(zone).isoformat()} [{zone.key}]; UTC {d.astimezone(timezone.utc).isoformat()}"
            )
    rendered = "\n".join(
        [
            "EXACT MICROSOFT 365 CHANGE",
            args["operation"],
            plan["warning"],
            "Affected recipients: " + ", ".join(plan["recipients"]),
            *times,
            "Before:",
            json.dumps(clean(plan["before"]), ensure_ascii=False, indent=2),
            "After (complete requested parameters):",
            json.dumps(args, ensure_ascii=False, indent=2),
            "Graph fields:",
            json.dumps(plan["payload"], ensure_ascii=False, indent=2),
            "Staged file:",
            json.dumps(plan.get("staged"), indent=2),
        ]
    )
    if len(rendered) > 12000:
        raise M365Error("invalid_input")
    return rendered


class Coordinator:
    def __init__(
        self,
        graph: Graph,
        journal: Journal,
        settings: Settings,
        transfers: Transfers,
        identity: Callable[[], None],
        current_config: Callable[[], str],
        dispatch: Dispatch | None,
        approval_ready: bool,
    ) -> None:
        self.graph = graph
        self.journal = journal
        self.settings = settings
        self.transfers = transfers
        self.identity = identity
        self.current_config = current_config
        self.dispatch = dispatch
        self.approval_ready = approval_ready

    def prepare(self, args: Json, plan: Json) -> Json:
        try:
            rendered = preview(args, plan, self.settings)
        except Exception:
            if plan.get("staged"):
                self.transfers.discard(plan["staged"])
            raise
        pid = self.journal.save(
            {
                "args": args,
                "plan": plan,
                "preview": rendered,
                "config": self.current_config(),
                "created": time.time(),
            }
        )
        return {
            "ok": True,
            "data": {
                "proposal_id": pid,
                "preview": rendered,
                "expires_in_seconds": 600,
                "writes_enabled": self.settings.writes_for(args["operation"].split(".")[0]),
                "approval_available": self.approval_ready,
            },
            "source": {"workload": args["operation"].split(".")[0]},
            "warnings": [],
        }

    def validate(self, pid: str, proposal: Json) -> None:
        self.journal.load(pid)  # expiry and authenticated ciphertext checked again
        self.identity()
        if proposal["config"] != self.current_config():
            raise M365Error("proposal_changed")
        if not self.settings.writes_for(proposal["args"]["operation"].split(".")[0]):
            raise M365Error("approval_unavailable")
        for pre in proposal["plan"]["preconditions"]:
            if digest(self.graph.get(pre["path"])) != pre["digest"]:
                raise M365Error("proposal_changed")
        if proposal["plan"].get("staged"):
            self.transfers.staged_bytes(proposal["plan"]["staged"])

    def apply(self, pid: str) -> Json:
        prior = self.journal.prior(pid)
        if prior:
            return prior
        if not self.approval_ready or self.dispatch is None:
            raise M365Error("approval_unavailable")
        # Claim before any fallible validation: stale callers must not finalize
        # another caller's execution or overwrite its durable result.
        if not self.journal.transition(pid, "prepared", "awaiting_approval"):
            prior = self.journal.prior(pid)
            if prior is not None:
                return prior
            raise M365Error("outcome_unknown")
        try:
            proposal = self.journal.load(pid)
            self.validate(pid, proposal)
        except M365Error as e:
            return self.journal.finish(
                pid,
                "expired" if e.code == "proposal_expired" else "conflict",
                e.result(),
                expected="awaiting_approval",
            )
        if not confirm(self.dispatch, proposal["preview"]):
            return self.journal.finish(
                pid,
                "cancelled",
                M365Error("approval_denied").result(),
                expected="awaiting_approval",
            )
        try:
            self.validate(pid, proposal)
        except M365Error as e:
            return self.journal.finish(pid, "conflict", e.result(), expected="awaiting_approval")
        if not self.journal.transition(pid, "awaiting_approval", "executing"):
            raise M365Error("outcome_unknown")
        args = proposal["args"]
        plan = proposal["plan"]
        operation = args["operation"]
        payload = dict(plan["payload"])
        try:
            if operation == "mail.attach_file":
                payload["contentBytes"] = base64.b64encode(
                    self.transfers.staged_bytes(plan["staged"])
                ).decode()
            response = self.graph.mutate(plan["method"], plan["path"], payload)
            if operation == "sharepoint.upload_new":
                if not response.get("uploadUrl"):
                    raise M365Error("outcome_unknown")
                response = self.transfers.upload(response["uploadUrl"], plan["staged"])
        except M365Error as e:
            return self.journal.finish(
                pid,
                "outcome_unknown" if e.code == "outcome_unknown" else "conflict",
                e.result(),
                expected="executing",
            )
        except Exception:
            return self.journal.finish(
                pid, "outcome_unknown", M365Error("outcome_unknown").result(), expected="executing"
            )
        rid = response.get("id")
        if plan["method"] == "PATCH" or operation == "calendar.cancel":
            rid = rid or args.get("event_id") or args.get("message_id") or args.get("task_id")
        result: Json = {
            "ok": True,
            "data": {"state": "applied_unverified", "resource_id": rid, "proposal_id": pid},
            "source": {"workload": operation.split(".")[0], "operation": operation},
            "request_id": self.graph.request_id,
            "warnings": ["Do not repeat this write; inspect/reconcile read-only."],
        }
        self.journal.finish(pid, "applied_unverified", result, expected="executing")
        try:
            if operation == "calendar.cancel":
                try:
                    readback = self.graph.get(plan["verify_path"])
                    verified = readback.get("isCancelled") is True
                except M365Error as e:
                    verified = e.code == "not_found"
            else:
                if not isinstance(rid, str) or not rid:
                    raise M365Error("verification_failed")
                if operation == "mail.reply_draft":
                    path = "/me/messages/" + segment(rid)
                elif operation == "sharepoint.upload_new":
                    path = "/drives/" + segment(plan["drive_id"]) + "/items/" + segment(rid)
                elif plan["method"] == "PATCH":
                    path = plan["path"]
                else:
                    path = plan["path"] + "/" + segment(rid)
                readback = self.graph.get(path)
                verified = readback.get("id") == rid and matching(readback, plan["expected"])
                if "contains_body" in plan:
                    body = readback.get("body", {})
                    verified = (
                        verified
                        and plan["contains_body"]
                        in text(
                            body.get("content", ""),
                            str(body.get("contentType", "")).casefold() == "html",
                        )["text"]
                    )
                if operation in {"sharepoint.upload_new", "mail.attach_file"}:
                    artifact = self.transfers.download(
                        self.graph,
                        path + ("/content" if operation == "sharepoint.upload_new" else "/$value"),
                    )
                    verified = verified and artifact["sha256"] == plan["staged"]["sha256"]
            if verified:
                result["data"]["state"] = "verified"
                result["warnings"] = []
                self.journal.finish(pid, "verified", result, expected="applied_unverified")
                if plan.get("staged"):
                    self.transfers.discard(plan["staged"])
        except Exception:
            pass  # Mutation already succeeded. Never reclassify it as not-applied.
        return result
