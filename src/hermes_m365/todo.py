from __future__ import annotations

from html import escape

from .errors import M365Error
from .service import Json, Service, utc


class Todo(Service):
    name = "todo"

    def base(self, list_id: str) -> str:
        return "/me/todo/lists/" + self.seg(list_id) + "/tasks"

    def read(self, args: Json) -> Json:
        action = args["action"]
        if action == "lists":
            result = self.page("/me/todo/lists", args)
            for row in result["data"]:
                row["task_access_available"] = (
                    row.get("isOwner") is True and row.get("isShared") is False
                )
            return result
        self.personal_list(args["list_id"])
        base = self.base(args["list_id"])
        if action == "tasks":
            return self.page(base, args)
        if action == "get":
            return self.single(
                self.graph.get(base + "/" + self.seg(args["task_id"])), list_id=args["list_id"]
            )
        if action == "search":
            # One provider page per call; scan <=50 items, preserve continuation even with zero hits.
            result = self.page(base, args)
            query = args["query"].casefold()
            result["data"] = [
                v
                for v in result["data"]
                if query
                in (
                    str(v.get("title", "")) + " " + str(v.get("body", {}).get("text", ""))
                ).casefold()
            ]
            result["incomplete"] = not result["complete"]
            return result
        raise M365Error("unsupported_operation")

    def prepare(self, args: Json) -> Json:
        pre = [self.personal_list(args["list_id"])]
        path = self.base(args["list_id"])
        method = "POST"
        before: Json = {}
        if args["operation"] == "todo.update":
            path += "/" + self.seg(args["task_id"])
            method = "PATCH"
            snap = self.snapshot(path)
            pre.append(snap)
            before = snap["before"]
        payload: Json = {}
        for field in ["title", "importance", "status"]:
            if field in args:
                payload[field] = args[field]
        if "body_text" in args:
            payload["body"] = {
                "contentType": "html",
                "content": "<p>" + escape(args["body_text"]).replace("\n", "<br>") + "</p>",
            }
        for field, key in [("due_at", "dueDateTime"), ("reminder_at", "reminderDateTime")]:
            if field in args:
                payload[key] = utc(args[field]) if args[field] is not None else None
        if "reminder_at" in args:
            payload["isReminderOn"] = args["reminder_at"] is not None
        if method == "POST":
            payload.update(
                {"status": "notStarted", "isReminderOn": args.get("reminder_at") is not None}
            )
        return {
            "method": method,
            "path": path,
            "payload": payload,
            "expected": dict(payload),
            "preconditions": pre,
            "before": before,
            "recipients": [],
            "warning": "Task reminder changes may notify you. Revision checks are best effort; atomic conditional-write support is not proven.",
        }
