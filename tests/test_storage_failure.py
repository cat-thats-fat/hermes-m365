import json

from test_integration import WRITES


def test_journal_failure_after_mutation_is_unknown_not_safe_to_repeat(runtime, monkeypatch):
    r, server, _ = runtime
    prepared = json.loads(r.handle("hermes_m365_prepare_write", WRITES[0]))
    pid = prepared["data"]["proposal_id"]

    def fail(*args, **kwargs):
        raise OSError("synthetic durable outcome write failure")

    monkeypatch.setattr(r.journal, "finish", fail)
    result = json.loads(r.handle("hermes_m365_apply_write", {"proposal_id": pid}))
    assert result["error"]["code"] == "outcome_unknown"
    assert sum(q.method == "POST" for q in server.calls) == 1
    before = len(server.calls)
    again = json.loads(r.handle("hermes_m365_apply_write", {"proposal_id": pid}))
    assert again["error"]["code"] == "outcome_unknown"
    assert len(server.calls) == before
