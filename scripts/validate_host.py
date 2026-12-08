"""Invoke real Hermes doctor/validate entry functions in a disposable home.

Avoids Hermes CLI startup/PM activation; installs/enables nothing. Reference
source is read-only PYTHONPATH for this test process, not plugin runtime wiring.
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("source", type=Path)
p.add_argument("plugin", type=Path)
p.add_argument("mode", choices=["doctor", "validate"])
a = p.parse_args()
with tempfile.TemporaryDirectory(
    prefix="hermes-m365-validation-", dir=os.environ["TMPDIR"]
) as temporary:
    env = {
        "PATH": os.environ["PATH"],
        "HOME": temporary,
        "HERMES_HOME": temporary + "/profile",
        "PYTHONPATH": str(a.source.resolve()),
        "TMPDIR": temporary,
        "PYTHONNOUSERSITE": "1",
    }
    if a.mode == "doctor":
        code = "from hermes_cli.plugins_cmd import cmd_plugin_doctor; import sys; cmd_plugin_doctor(sys.argv[1],ci=True)"
    else:
        code = "from hermes_cli.plugins_cmd_catalog import cmd_validate; import sys; cmd_validate(sys.argv[1],as_json=True,install_deps=False)"
    result = subprocess.run(
        [sys.executable, "-c", code, str(a.plugin.resolve())],
        env=env,
        cwd=temporary,
        text=True,
        capture_output=True,
        check=False,
    )
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    raise SystemExit(result.returncode)
