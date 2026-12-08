"""Read-only source contract probe; no OAuth, account data or live profile access.

Run in the project's isolated uv environment with --with host import prerequisites.
PYTHONPATH to reference host source is test-only, never part of the plugin artifact.
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("source", type=Path)
a = p.parse_args()
with tempfile.TemporaryDirectory(prefix="hermes-m365-host-", dir=os.environ["TMPDIR"]) as temporary:
    env = {
        "PATH": os.environ["PATH"],
        "HOME": temporary,
        "HERMES_HOME": temporary + "/profile",
        "PYTHONPATH": str(a.source.resolve()),
        "TMPDIR": temporary,
        "PYTHONNOUSERSITE": "1",
    }
    code = r"""
import json, inspect, socket
# Block sockets before host imports as well as dispatch.
def blocked(*a,**k): raise RuntimeError("network forbidden in host contract probe")
class BlockedSocket(socket.socket):
    def __init__(self,*a,**k): blocked()
socket.socket=BlockedSocket
socket.create_connection=blocked
from hermes_cli.plugins import PluginContext,PluginManager,PluginManifest
print("Manager:",inspect.signature(PluginManager))
print("Manifest:",inspect.signature(PluginManifest))
from pathlib import Path
import os
manifest=PluginManifest(name="hermes-m365-synthetic-probe",version="0.0.0",description="Synthetic no-account probe")
manager=PluginManager(scope_key=os.environ["HERMES_HOME"])
ctx=PluginContext(manifest,manager)
import tools.clarify_tool
raw=ctx.dispatch_tool("clarify",{"questions":[{"question":"No Microsoft action will be performed. Synthetic unavailable-path check.","choices":["Cancel","Approve this exact change"]}]})
result=json.loads(raw)
print(json.dumps({"dispatch_result":result},sort_keys=True))
assert result.get("error")=="Clarify tool is not available in this execution context.", result
print("PASS: real PluginContext -> registry -> clarify has no human callback; writes must remain disabled.")
"""
    completed = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        cwd=temporary,
        check=False,
        text=True,
        capture_output=True,
    )
    print(completed.stdout, end="")
    print(completed.stderr, end="", file=sys.stderr)
    raise SystemExit(completed.returncode)
