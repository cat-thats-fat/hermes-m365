from .errors import M365Error
from .service import Json, Service
from .transfers import filename

META = "id,name,size,file,folder,parentReference,webUrl,eTag,sharepointIds"


class Sharepoint(Service):
    name = "sharepoint"

    def base(self, drive_id: str) -> str:
        return "/drives/" + self.seg(drive_id) + "/items/"

    def read(self, args: Json) -> Json:
        action = args["action"]
        if action == "sites":
            return self.page("/sites", args, {"search": args["query"]})
        if action == "drives":
            return self.page(
                "/sites/" + self.seg(args["site_id"]) + "/drives",
                args,
                {"$select": "id,name,webUrl,driveType"},
            )
        if action == "search":
            return self.search(args, "driveItem")
        self.check_drive(args["drive_id"])
        base = self.base(args["drive_id"])
        if action == "children":
            return self.page(
                base + self.seg(args["folder_id"]) + "/children", args, {"$select": META}
            )
        path = base + self.seg(args["item_id"])
        item = self.graph.get(path, {"$select": META})
        if action == "get":
            return self.single(item, drive_id=args["drive_id"])
        if action == "download":
            if "file" not in item:
                raise M365Error("unsupported_operation")
            return self.single(
                self.transfers.download(self.graph, path + "/content"),
                drive_id=args["drive_id"],
                item_id=args["item_id"],
            )
        raise M365Error("unsupported_operation")

    def prepare(self, args: Json) -> Json:
        destinations = [
            d for d in self.settings.upload_destinations if d.alias == args["destination_alias"]
        ]
        if len(destinations) != 1:
            raise M365Error("permission_denied")
        destination = destinations[0]
        filename(args["filename"])
        self.check_drive(destination.drive_id)
        listing = self.graph.get(
            "/sites/" + self.seg(destination.site_id) + "/drives", {"$top": 50}
        )
        if not any(
            v.get("id") == destination.drive_id and v.get("driveType") == "documentLibrary"
            for v in listing.get("value", [])
        ):
            raise M365Error("permission_denied")
        parent = self.base(destination.drive_id) + self.seg(destination.folder_id)
        snap = self.snapshot(parent)
        if "folder" not in snap["before"]:
            raise M365Error("unsupported_operation")
        staged = self.transfers.stage(args["source_path"], args["filename"])
        return {
            "method": "POST",
            "path": parent + ":/" + self.seg(args["filename"]) + ":/createUploadSession",
            "payload": {
                "item": {"@microsoft.graph.conflictBehavior": "fail", "name": args["filename"]}
            },
            "expected": {"name": args["filename"], "size": staged["size"]},
            "preconditions": [snap],
            "before": {"destination": destination.model_dump()},
            "recipients": [],
            "staged": staged,
            "drive_id": destination.drive_id,
            "warning": "Create a NEW file only; existing filename conflicts fail. Upload can expose bytes to folder members and trigger workflows. Selected-site upload support remains unverified in a tenant.",
        }
