from __future__ import annotations

from .errors import M365Error
from .service import Json, Service, addresses, emails

SELECT = "id,subject,from,toRecipients,receivedDateTime,bodyPreview,isDraft,webLink,hasAttachments"
FULL = SELECT + ",body,ccRecipients,bccRecipients,replyTo,conversationId,changeKey"


class Mail(Service):
    name = "mail"

    def path(self, message_id: str) -> str:
        return "/me/messages/" + self.seg(message_id)

    def read(self, args: Json) -> Json:
        action = args["action"]
        if action == "search":
            return self.page(
                "/me/messages",
                args,
                {
                    "$search": '"' + args["query"].replace("\\", "\\\\").replace('"', '\\"') + '"',
                    "$select": SELECT,
                },
            )
        path = self.path(args["message_id"])
        if action == "get":
            return self.single(self.graph.get(path, {"$select": FULL}))
        if action == "attachments":
            return self.page(
                path + "/attachments", args, {"$select": "id,name,contentType,size,isInline"}
            )
        if action == "download_attachment":
            path += "/attachments/" + self.seg(args["attachment_id"])
            metadata = self.graph.get(path, {"$select": "id,name,contentType,size"})
            if metadata.get("@odata.type") != "#microsoft.graph.fileAttachment":
                raise M365Error("unsupported_operation")
            return self.single(
                self.transfers.download(self.graph, path + "/$value"),
                message_id=args["message_id"],
                attachment_id=args["attachment_id"],
            )
        raise M365Error("unsupported_operation")

    def prepare(self, args: Json) -> Json:
        op = args["operation"]
        pre = []
        before: Json = {}
        recipients = []
        method = "POST"
        path = "/me/messages"
        expected: Json = {}
        extra: Json = {}
        if "message_id" in args:
            path = self.path(args["message_id"])
            snap = self.snapshot(path)
            pre.append(snap)
            before = snap["before"]
            if (
                op in {"mail.update_draft", "mail.attach_file"}
                and before.get("isDraft") is not True
            ):
                raise M365Error("unsupported_operation")
        payload: Json = {}
        mapping = {
            "subject": "subject",
            "to": "toRecipients",
            "cc": "ccRecipients",
            "bcc": "bccRecipients",
        }
        if op in {"mail.create_draft", "mail.update_draft"}:
            method = "PATCH" if op == "mail.update_draft" else "POST"
            for field, key in mapping.items():
                if field in args:
                    payload[key] = (
                        addresses(args[field]) if field in {"to", "cc", "bcc"} else args[field]
                    )
            if "body_text" in args:
                payload["body"] = {"contentType": "Text", "content": args["body_text"]}
            for field in ["toRecipients", "ccRecipients", "bccRecipients"]:
                recipients += emails(payload.get(field) or before.get(field, []))
            expected = {**payload, "isDraft": True}
        elif op == "mail.reply_draft":
            path += "/createReplyAll" if args["reply_all"] else "/createReply"
            payload = {"comment": args["body_text"]}
            own = {
                str(self.me.get("mail", "")).casefold(),
                str(self.me.get("userPrincipalName", "")).casefold(),
            }
            targets = emails(before.get("replyTo") or [before.get("from", {})])
            to = targets + (emails(before.get("toRecipients", [])) if args["reply_all"] else [])
            to = list(dict.fromkeys(v.casefold() for v in to if v.casefold() not in own))
            cc = (
                list(
                    dict.fromkeys(
                        v.casefold()
                        for v in emails(before.get("ccRecipients", []))
                        if v.casefold() not in own and v.casefold() not in to
                    )
                )
                if args["reply_all"]
                else []
            )
            if not to:
                raise M365Error("unsupported_operation")
            recipients = to + cc
            expected = {
                "isDraft": True,
                "toRecipients": addresses(to),
                "ccRecipients": addresses(cc),
            }
            extra["contains_body"] = args["body_text"]
        elif op == "mail.attach_file":
            staged = self.transfers.stage(args["source_path"], args["filename"])
            if staged["size"] >= 3 * 1024 * 1024:
                self.transfers.discard(staged)
                raise M365Error("unsupported_operation")
            path += "/attachments"
            payload = {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": args["filename"],
                "contentType": args["content_type"],
            }
            expected = {"name": args["filename"], "size": staged["size"]}
            extra["staged"] = staged
        else:
            raise M365Error("unsupported_operation")
        return {
            "method": method,
            "path": path,
            "payload": payload,
            "expected": expected,
            "preconditions": pre,
            "before": before,
            "recipients": recipients,
            "warning": "No ordinary email will be sent. Draft changes do not send mail. Revision checks are best effort; atomic draft-only updates are not proven.",
            **extra,
        }
