"""Synthetic byte transfers through the actual runtime/coordinator."""

import base64
import hashlib
import json
from pathlib import Path

import httpx
import pytest
from test_integration import CLIENT, TENANT, USER, Server

from hermes_m365.approval import APPROVE
from hermes_m365.graph import Graph
from hermes_m365.runtime import Runtime
from hermes_m365.settings import Settings
from hermes_m365.transfers import CHUNK, Transfers


class FileServer(Server):
    def __init__(self, data):
        super().__init__()
        self.data = data
        self.chunks = []
        self.conflict = False
        self.timeout = False

    def __call__(self, req):
        path = req.url.path.removeprefix("/v1.0")
        if req.url.host == "tenant.sharepoint.com":
            self.calls.append(req)
            assert "Authorization" not in req.headers
            if req.method == "PUT":
                if self.timeout:
                    raise httpx.ReadTimeout("synthetic uncertain PUT")
                self.chunks.append((req.headers["Content-Range"], req.content))
                end = int(req.headers["Content-Range"].split("/")[0].split("-")[-1]) + 1
                if end < len(self.data):
                    return httpx.Response(202, json={"nextExpectedRanges": [f"{end}-"]})
                return httpx.Response(
                    201, json={"id": "uploaded", "name": "file.txt", "size": len(self.data)}
                )
            return httpx.Response(200, content=self.data, headers={"Content-Type": "text/plain"})
        if path.endswith("/createUploadSession"):
            self.calls.append(req)
            assert json.loads(req.content)["item"]["@microsoft.graph.conflictBehavior"] == "fail"
            return (
                httpx.Response(409)
                if self.conflict
                else httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://tenant.sharepoint.com/upload?sig=SYNTHETIC_SIGNED_SECRET"
                    },
                )
            )
        if path == "/drives/d/items/uploaded":
            self.calls.append(req)
            return httpx.Response(
                200, json={"id": "uploaded", "name": "file.txt", "size": len(self.data)}
            )
        if path.endswith("/content") or path.endswith("/$value"):
            self.calls.append(req)
            return httpx.Response(
                302,
                headers={
                    "Location": "https://tenant.sharepoint.com/download?sig=SYNTHETIC_SIGNED_SECRET"
                },
            )
        if path == "/me/messages/m/attachments" and req.method == "POST":
            self.calls.append(req)
            assert base64.b64decode(json.loads(req.content)["contentBytes"]) == self.data
            return httpx.Response(201, json={"id": "attached"})
        if path.endswith("/attachments/attached"):
            self.calls.append(req)
            return httpx.Response(
                200,
                json={
                    "id": "attached",
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": "file.txt",
                    "size": len(self.data),
                    "contentBytes": "SHOULD_NOT_SURFACE",
                },
            )
        return super().__call__(req)


def build(tmp_path, data):
    server = FileServer(data)
    source = tmp_path / "source"
    source.mkdir()
    path = source / "file.txt"
    path.write_bytes(data)
    settings = Settings(
        tenant_id=TENANT,
        client_id=CLIENT,
        expected_user_id=USER,
        enable_writes=True,
        mail_writes=True,
        sharepoint_writes=True,
        sharepoint_hosts=["tenant.sharepoint.com"],
        upload_destinations=[
            {"alias": "approved", "site_id": "s", "drive_id": "d", "folder_id": "f"}
        ],
        upload_source_roots=[str(source)],
        artifact_root=str(tmp_path / "artifacts"),
    )
    transport = httpx.MockTransport(server)
    t = Transfers(settings, tmp_path / "stage", transport=transport)
    runtime = Runtime(
        settings,
        tmp_path / "profile",
        graph=Graph(lambda: "SYNTHETIC_BEARER_SECRET", transport=transport),
        key=b"f" * 32,
        dispatch=lambda *_: {
            "outcome": "submitted",
            "responses": [{"status": "answered", "user_response": APPROVE}],
        },
        approval_ready=True,
        transfers=t,
    )
    return runtime, server, path


@pytest.mark.parametrize("operation", ["mail.attach_file", "sharepoint.upload_new"])
def test_real_staging_execution_and_hash_readback(tmp_path, operation, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    data = b"synthetic-file" if operation.startswith("mail") else b"x" * (CHUNK + 7)
    runtime, server, path = build(tmp_path, data)
    args = {"operation": operation, "source_path": str(path), "filename": "file.txt"}
    args.update(
        {"message_id": "m"} if operation.startswith("mail") else {"destination_alias": "approved"}
    )
    try:
        prepared = json.loads(runtime.handle("hermes_m365_prepare_write", args))
        assert prepared["ok"], prepared
        assert all(req.method == "GET" for req in server.calls)
        path.write_bytes(b"CHANGED ORIGINAL")
        result = json.loads(
            runtime.handle(
                "hermes_m365_apply_write", {"proposal_id": prepared["data"]["proposal_id"]}
            )
        )
        assert result["data"]["state"] == "verified", result
        if operation.startswith("sharepoint"):
            assert [r for r, _ in server.chunks] == [
                f"bytes 0-{CHUNK - 1}/{len(data)}",
                f"bytes {CHUNK}-{len(data) - 1}/{len(data)}",
            ]
            assert b"".join(chunk for _, chunk in server.chunks) == data
        assert "SYNTHETIC_SIGNED_SECRET" not in json.dumps(result)
        assert "SYNTHETIC_SIGNED_SECRET" not in caplog.text
        assert "SYNTHETIC_BEARER_SECRET" not in caplog.text
    finally:
        runtime.close()


@pytest.mark.parametrize("mode", ["conflict", "timeout"])
def test_upload_conflict_and_timeout_never_restart(tmp_path, mode):
    runtime, server, path = build(tmp_path, b"synthetic")
    prepared = json.loads(
        runtime.handle(
            "hermes_m365_prepare_write",
            {
                "operation": "sharepoint.upload_new",
                "source_path": str(path),
                "filename": "file.txt",
                "destination_alias": "approved",
            },
        )
    )
    setattr(server, mode, True)
    try:
        pid = prepared["data"]["proposal_id"]
        result = json.loads(runtime.handle("hermes_m365_apply_write", {"proposal_id": pid}))
        assert result["error"]["code"] == (
            "conflict" if mode == "conflict" else "outcome_unknown"
        ), result
        count = len(server.calls)
        runtime.handle("hermes_m365_apply_write", {"proposal_id": pid})
        assert len(server.calls) == count
        assert sum(req.url.path.endswith("/createUploadSession") for req in server.calls) == 1
    finally:
        runtime.close()


@pytest.mark.parametrize(
    "service,args",
    [
        ("mail", {"action": "download_attachment", "message_id": "m", "attachment_id": "attached"}),
        ("sharepoint", {"action": "download", "drive_id": "d", "item_id": "i"}),
    ],
)
def test_binary_reads_return_artifacts(tmp_path, service, args):
    runtime, server, _ = build(tmp_path, b"synthetic")
    try:
        result = json.loads(runtime.handle("hermes_m365_" + service, args))
        assert result["ok"], result
        assert Path(result["data"]["path"]).read_bytes() == b"synthetic"
        assert result["data"]["sha256"] == hashlib.sha256(b"synthetic").hexdigest()
        assert "SHOULD_NOT_SURFACE" not in json.dumps(result)
    finally:
        runtime.close()


@pytest.mark.parametrize(
    "operation",
    ["mail.send", "mail.delete", "teams.send", "todo.delete", "sharepoint.overwrite", "http"],
)
def test_forbidden_operations_before_auth(tmp_path, operation):
    r = Runtime(Settings(), tmp_path)
    result = json.loads(
        r.handle("hermes_m365_prepare_write", {"operation": operation, "approved": True})
    )
    assert result["error"]["code"] == "invalid_input"
    assert not list(tmp_path.iterdir())
