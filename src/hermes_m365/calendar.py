from __future__ import annotations

import uuid
from zoneinfo import ZoneInfo

from .errors import M365Error
from .service import Json, Service, emails, utc


class Calendar(Service):
    name = "calendar"

    def base(self, calendar_id: str) -> str:
        return "/me/calendars/" + self.seg(calendar_id)

    def read(self, args: Json) -> Json:
        action = args["action"]
        if action == "calendars":
            return self.page(
                "/me/calendars", args, {"$select": "id,name,canEdit,owner,isDefaultCalendar"}
            )
        if action == "availability":
            raw = self.graph.post_read(
                "/me/calendar/getSchedule",
                {
                    "schedules": args["addresses"],
                    "startTime": utc(args["start"]),
                    "endTime": utc(args["end"]),
                    "availabilityViewInterval": 30,
                },
            )
            return self.single(raw)
        base = self.base(args["calendar_id"])
        # /me/calendars may include shared calendars; own mailbox only.
        self.own_calendar(args["calendar_id"])
        if action == "view":
            return self.page(
                base + "/calendarView",
                args,
                {"startDateTime": args["start"], "endDateTime": args["end"]},
            )
        if action == "get":
            return self.single(
                self.graph.get(base + "/events/" + self.seg(args["event_id"])),
                calendar_id=args["calendar_id"],
            )
        raise M365Error("unsupported_operation")

    def prepare(self, args: Json) -> Json:
        op = args["operation"]
        base = self.base(args["calendar_id"])
        pre = [self.own_calendar(args["calendar_id"])]
        before: Json = {}
        method = "POST"
        path = base + "/events"
        if op != "calendar.create":
            path += "/" + self.seg(args["event_id"])
            snap = self.snapshot(path)
            pre.append(snap)
            before = snap["before"]
            if (
                before.get("isOrganizer") is not True
                or before.get("type") != "singleInstance"
                or before.get("seriesMasterId")
                or before.get("isAllDay") is True
            ):
                raise M365Error("unsupported_operation")
        recipients = emails(before.get("attendees", [])) + args.get("attendees", [])
        recipients = list(dict.fromkeys(v.casefold() for v in recipients))
        payload: Json = {}
        expected: Json = {}
        extra: Json = {}
        if op == "calendar.cancel":
            path = "/me/events/" + self.seg(args["event_id"]) + "/cancel"
            payload = {"comment": args["comment"]}
            extra["verify_path"] = base + "/events/" + self.seg(args["event_id"])
        else:
            if op == "calendar.update":
                method = "PATCH"
            for key in ["subject", "start", "end", "attendees", "location", "reminder_minutes"]:
                if key not in args:
                    continue
                value = args[key]
                if key in {"start", "end"}:
                    payload[key] = utc(value)
                elif key == "attendees":
                    payload[key] = [
                        {"emailAddress": {"address": v}, "type": "required"} for v in value
                    ]
                elif key == "location":
                    payload[key] = {"displayName": value}
                elif key == "reminder_minutes":
                    payload["reminderMinutesBeforeStart"] = value
                else:
                    payload[key] = value
            if op == "calendar.create":
                ZoneInfo(args["display_timezone"])
                payload.update(
                    {
                        "body": {"contentType": "Text", "content": args["body_text"]},
                        "transactionId": str(uuid.uuid4()),
                        "isReminderOn": True,
                        "isOnlineMeeting": args["online_meeting"],
                    }
                )
                if args["online_meeting"]:
                    payload["onlineMeetingProvider"] = "teamsForBusiness"
            expected = dict(payload)
        return {
            "method": method,
            "path": path,
            "payload": payload,
            "expected": expected,
            "preconditions": pre,
            "before": before,
            "recipients": recipients,
            "warning": "This calendar change may send invitations/updates/cancellations to these people: "
            + ", ".join(recipients)
            + ". Revision checks are best effort; atomic conditional-write support is not proven.",
            **extra,
        }
