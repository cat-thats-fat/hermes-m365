"""Regression evidence for synthetic concurrent apply and upload response failures."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event, current_thread

import httpx
import pytest
from test_files_and_denials import build
from test_integration import WRITES, Server
from test_regressions import make

from hermes_m365.errors import M365Error
from hermes_m365.journal import Journal
from hermes_m365.logging_policy import PrivateClient


def test_stale_apply_cannot_overwrite_verified_outcome(tmp_path, monkeypatch):
    server = Server()
    runtime = make(tmp_path, server)
    prepared = json.loads(runtime.handle("hermes_m365_prepare_write", WRITES[2]))
    pid = prepared["data"]["proposal_id"]
    stale_read = Event()
    release = Event()
    real_prior = runtime.journal.prior
    delayed = False

    def prior(proposal_id):
        nonlocal delayed
        result = real_prior(proposal_id)
        if current_thread().name.startswith("stale") and not delayed:
            delayed = True
            assert result is None
            stale_read.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(runtime.journal, "prior", prior)
    try:
        with ThreadPoolExecutor(1, thread_name_prefix="stale") as pool:
            loser = pool.submit(runtime.handle, "hermes_m365_apply_write", {"proposal_id": pid})
            try:
                assert stale_read.wait(5)
                winner = json.loads(runtime.handle("hermes_m365_apply_write", {"proposal_id": pid}))
                assert winner["data"]["state"] == "verified"
            finally:
                release.set()
            repeated = json.loads(loser.result(timeout=5))
        assert runtime.journal.state(pid) == "verified"
        assert repeated == winner
        assert real_prior(pid) == winner
        assert sum(r.method == "PATCH" for r in server.calls) == 1
    finally:
        runtime.close()


def test_new_connection_does_not_reclassify_active_execution(tmp_path):
    path = tmp_path / "journal.sqlite"
    first = Journal(path, b"a" * 32, "synthetic")
    pid = first.save({"synthetic": True})
    assert first.transition(pid, "prepared", "executing")
    second = Journal(path, b"a" * 32, "synthetic")
    try:
        assert first.state(pid) == "executing"
        with pytest.raises(M365Error) as exc:
            second.prior(pid)
        assert exc.value.code == "outcome_unknown"
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize("response_body", [b"not-json", b"[]", b"", b"{}"])
def test_upload_malformed_success_remains_unknown(tmp_path, response_body):
    runtime, server, source = build(tmp_path, b"synthetic file bytes")
    runtime.transfers.client.close()

    def upload(request):
        server.calls.append(request)
        return httpx.Response(201, content=response_body)

    runtime.transfers.client = PrivateClient(transport=httpx.MockTransport(upload))
    try:
        prepared = json.loads(
            runtime.handle(
                "hermes_m365_prepare_write",
                {
                    "operation": "sharepoint.upload_new",
                    "source_path": str(source),
                    "filename": "file.txt",
                    "destination_alias": "approved",
                },
            )
        )
        pid = prepared["data"]["proposal_id"]
        outcome = json.loads(runtime.handle("hermes_m365_apply_write", {"proposal_id": pid}))
        assert outcome["error"]["code"] == "outcome_unknown"
        assert runtime.journal.state(pid) == "outcome_unknown"
        count = len(server.calls)
        assert (
            json.loads(runtime.handle("hermes_m365_apply_write", {"proposal_id": pid})) == outcome
        )
        assert len(server.calls) == count
        assert sum(r.method == "PUT" for r in server.calls) == 1
    finally:
        runtime.close()
