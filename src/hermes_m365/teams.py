from .errors import M365Error
from .service import Json, Service


class Teams(Service):
    name = "teams"

    def target(self, args: Json) -> str:
        target = args["target"]
        if target["kind"] == "chat":
            return "/chats/" + self.seg(target["chat_id"]) + "/messages"
        return (
            "/teams/"
            + self.seg(target["team_id"])
            + "/channels/"
            + self.seg(target["channel_id"])
            + "/messages"
        )

    def read(self, args: Json) -> Json:
        action = args["action"]
        if action == "teams":
            return self.page("/me/joinedTeams", args)
        if action == "channels":
            return self.page(
                "/teams/" + self.seg(args["team_id"]) + "/channels",
                args,
                {"$select": "id,displayName,webUrl,membershipType"},
            )
        if action == "chats":
            return self.page(
                "/me/chats", args, {"$select": "id,topic,chatType,webUrl,lastUpdatedDateTime"}
            )
        if action == "messages":
            return self.page(self.target(args), args)
        if action == "get":
            return self.single(
                self.graph.get(self.target(args) + "/" + self.seg(args["message_id"])),
                target=args["target"],
            )
        if action == "replies":
            path = (
                "/teams/"
                + self.seg(args["team_id"])
                + "/channels/"
                + self.seg(args["channel_id"])
                + "/messages/"
                + self.seg(args["message_id"])
                + "/replies"
            )
            result = self.page(path, args)
            result["source"].update({k: args[k] for k in ["team_id", "channel_id", "message_id"]})
            return result
        if action == "search":
            return self.search(args, "chatMessage")
        raise M365Error("unsupported_operation")
