"""Named-fixture read acceptance only; no write path. Never run during offline build."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from hermes_m365.runtime import Runtime
from hermes_m365.settings import Settings

p = argparse.ArgumentParser()
p.add_argument("--fixture", type=Path)
p.add_argument("--config", type=Path)
p.add_argument("--profile", type=Path)
p.add_argument("--reads", action="store_true")
a = p.parse_args()
if not (
    a.fixture and a.config and a.profile and a.reads and sys.stdin.isatty() and sys.stdout.isatty()
):
    print(
        "BLOCKED: requires --fixture, --config, --profile, --reads and contemporaneous direct human TTY authorization. No network performed."
    )
    raise SystemExit(2)
try:
    fixture = json.loads(a.fixture.read_text())
    settings = Settings.model_validate_json(a.config.read_text())
    if (
        fixture.get("synthetic") is not False
        or fixture["expected_user_id"] != settings.expected_user_id
    ):
        raise ValueError("real fixture/account mismatch")
    if not a.profile.is_absolute():
        raise ValueError("absolute profile required")
    # Build complete named operations before any authorization/network.
    jobs = {
        "mail": [
            ("mail", {"action": "get", "message_id": fixture["mail_message_id"]}),
            ("mail", {"action": "attachments", "message_id": fixture["mail_message_id"]}),
            (
                "mail",
                {
                    "action": "download_attachment",
                    "message_id": fixture["mail_message_id"],
                    "attachment_id": fixture["mail_attachment_id"],
                },
            ),
        ],
        "calendar": [
            (
                "calendar",
                {
                    "action": "view",
                    "calendar_id": fixture["calendar_id"],
                    "start": fixture["window_start"],
                    "end": fixture["window_end"],
                },
            ),
            (
                "calendar",
                {
                    "action": "availability",
                    "addresses": fixture["availability_addresses"],
                    "start": fixture["window_start"],
                    "end": fixture["window_end"],
                },
            ),
        ],
        "sharepoint": [
            (
                "sharepoint",
                {
                    "action": "get",
                    "drive_id": fixture["drive_id"],
                    "item_id": fixture["read_item_id"],
                },
            ),
            (
                "sharepoint",
                {
                    "action": "download",
                    "drive_id": fixture["drive_id"],
                    "item_id": fixture["read_item_id"],
                },
            ),
        ],
        "teams": [
            (
                "teams",
                {
                    "action": "get",
                    "target": fixture["teams_target"],
                    "message_id": fixture["teams_message_id"],
                },
            )
        ],
        "todo": [
            (
                "todo",
                {
                    "action": "get",
                    "list_id": fixture["todo_list_id"],
                    "task_id": fixture["todo_task_id"],
                },
            )
        ],
    }
    print(
        "Read only the named human-chosen fixtures; bytes may enter local artifacts, returned text may enter model/history. No searches, discovery crawl or workload writes."
    )
    if (
        input("Type 'Authorize these named fixture reads now': ")
        != "Authorize these named fixture reads now"
    ):
        raise ValueError("denied")
except (OSError, ValueError, KeyError):
    print("BLOCKED: invalid fixture/configuration or authorization denied. No network performed.")
    raise SystemExit(2)
runtime = Runtime(settings, a.profile)
report = {
    "time": datetime.now(timezone.utc).isoformat(),
    "live": True,
    "write_checks": "not performed",
    "workloads": {},
}
try:
    for workload, operations in jobs.items():
        outcome = "pass"
        codes = []
        for service, args in operations:
            result = json.loads(runtime.handle("hermes_m365_" + service, args))
            if not result.get("ok"):
                outcome = "blocked"
                codes.append(result["error"]["code"])
            elif (
                service == "sharepoint"
                and args["action"] == "download"
                and result["data"]["sha256"] != fixture["expected_file_sha256"]
            ):
                outcome = "fail"
                codes.append("hash_mismatch")
        report["workloads"][workload] = {"outcome": outcome, "codes": codes}
        print(workload + ": " + outcome)
finally:
    runtime.close()
out = Path(__file__).resolve().parents[1] / "ops/live-evidence"
out.mkdir(parents=True, exist_ok=True, mode=0o700)
path = out / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
path.write_text(json.dumps(report, indent=2) + "\n")
path.chmod(0o600)
raise SystemExit(0 if all(v["outcome"] == "pass" for v in report["workloads"].values()) else 1)
