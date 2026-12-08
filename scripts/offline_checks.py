"""Reproducible checks and real execution evidence; no account/OAuth calls."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--hermes-source", type=Path)
a = p.parse_args()
root = Path(__file__).resolve().parents[1]
env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME"}}
commands = [
    ["uv", "run", "--frozen", "pytest", "-q", "--disable-socket"],
    ["uv", "run", "--frozen", "ruff", "check", "."],
    ["uv", "run", "--frozen", "mypy", "src/hermes_m365"],
    ["uv", "run", "--frozen", "python", "scripts/check_manifest.py"],
    ["uv", "run", "--frozen", "python", "scripts/contract_sources.py"],
    ["uv", "build"],
    ["uv", "run", "--frozen", "python", "scripts/package_plugin.py"],
    ["uv", "run", "--frozen", "python", "scripts/verify_wheel.py"],
    ["uv", "run", "--frozen", "python", "scripts/check_clean_artifacts.py"],
]
if a.hermes_source:
    prefix = [
        "uv",
        "run",
        "--frozen",
        "--with",
        "ruamel.yaml>=0.18,<0.19",
        "--with",
        "python-dotenv>=1,<2",
        "--with",
        "rich>=14,<15",
        "--with",
        "psutil>=7,<8",
        "python",
    ]
    commands.append(prefix + ["scripts/host_contract.py", str(a.hermes_source.resolve())])
    for target in [root / "hermes_plugin", root / "dist/hermes-m365-native-0.1.0"]:
        for mode in ["doctor", "validate"]:
            commands.append(
                prefix
                + ["scripts/validate_host.py", str(a.hermes_source.resolve()), str(target), mode]
            )
results = []
for command in commands:
    started = time.monotonic()
    completed = subprocess.run(
        command, cwd=root, env=env, text=True, capture_output=True, check=False
    )
    results.append(
        {
            "command": command,
            "returncode": completed.returncode,
            "seconds": round(time.monotonic() - started, 3),
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }
    )
    print(("PASS " if completed.returncode == 0 else "FAIL ") + " ".join(command), flush=True)
    if completed.returncode:
        print(completed.stdout)
        print(completed.stderr, file=sys.stderr)
        break
artifacts = {
    str(path.relative_to(root)): {
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    for path in (root / "dist").glob("*")
    if path.is_file()
}
report = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "microsoft_or_oauth_calls": "NOT PERFORMED",
    "production_writes": "DISABLED; Desktop human callback unsupported/unproven",
    "environment": "project uv venv, ambient PYTHONPATH/PYTHONHOME removed; module-origin/version assertion in pytest",
    "results": results,
    "artifacts": artifacts,
    "all_passed": len(results) == len(commands) and all(r["returncode"] == 0 for r in results),
}


def scrub(text: str) -> str:
    """Evidence is committed; keep the local account name and temp roots out of it."""
    labels = {}
    for raw, label in [(tempfile.gettempdir(), "<tmp>"), (str(Path.home()), "~")]:
        labels[raw] = label
        labels[os.path.realpath(raw)] = label
    for path in sorted(labels, key=len, reverse=True):
        text = text.replace(path, labels[path])
    return text


(root / "ops/offline-evidence.json").write_text(scrub(json.dumps(report, indent=2)) + "\n")
print("Evidence: ops/offline-evidence.json")
raise SystemExit(0 if report["all_passed"] else 1)
