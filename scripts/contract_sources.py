import json
from pathlib import Path

from hermes_m365.models import READ_FIELDS, WRITE_MODELS

root = Path(__file__).resolve().parents[1]
contracts = json.loads((root / "ops/endpoint-contracts.json").read_text())
expected = {s + "." + action for s, actions in READ_FIELDS.items() for action in actions}
for model in WRITE_MODELS:
    expected.add(model.model_fields["operation"].annotation.__args__[0])
assert set(contracts) == expected, {
    "missing": sorted(expected - set(contracts)),
    "extra": sorted(set(contracts) - expected),
}
for operation, row in contracts.items():
    assert all(
        row.get(k)
        for k in [
            "method",
            "path",
            "scopes",
            "source",
            "conditional_write",
            "verification",
            "parameters",
            "response",
        ]
    ), operation
    assert row["source"].startswith("https://learn.microsoft.com/en-us/graph/api/"), operation
print(
    f"PASS: {len(expected)} finite operations have endpoint/scopes/source/verification contracts. Tenant verification: NOT PERFORMED."
)
