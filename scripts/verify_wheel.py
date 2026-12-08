"""Install and exercise the wheel offline outside the source tree."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
wheel = root / "dist/hermes_m365-0.1.0-py3-none-any.whl"
assert wheel.is_file()
with tempfile.TemporaryDirectory(
    prefix="hermes-m365-wheel-", dir=os.environ["TMPDIR"]
) as temporary:
    base = Path(temporary)
    venv = base / "venv"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(base / "home"),
        "HERMES_HOME": str(base / "hermes-home"),
        "TMPDIR": temporary,
        "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(Path.home() / ".cache/uv")),
    }
    # Preserve uv's actual configured cache path when supplied; offline resolver never calls the network.
    subprocess.run(["uv", "venv", "--python", sys.executable, str(venv)], check=True)
    python = venv / "bin/python"
    # Run installer with original cache configuration but without PYTHONPATH/PYTHONHOME.
    install_env = {
        k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}
    }
    install_env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    subprocess.run(
        ["uv", "sync", "--frozen", "--offline", "--no-dev", "--no-install-project"],
        cwd=root,
        env=install_env,
        check=True,
    )
    subprocess.run(
        ["uv", "pip", "install", "--offline", "--no-deps", "--python", str(python), str(wheel)],
        env=install_env,
        check=True,
    )
    subprocess.run(["uv", "pip", "check", "--python", str(python)], env=install_env, check=True)
    code = r"""
import json,os,socket,sys
from pathlib import Path
class BlockedSocket(socket.socket):
    def __init__(self,*a,**k): raise RuntimeError("network forbidden")
socket.socket=BlockedSocket
import hermes_m365
assert Path(hermes_m365.__file__).is_relative_to(Path(sys.prefix))
from hermes_m365.plugin import register
class Context:
    def __init__(self): self.tools={}
    def register_tool(self,**kw): self.tools[kw["name"]]=kw
    def register_skill(self,*args): assert args[1].is_file()
    def get_config(self,key,default=None): return default
    def dispatch_tool(self,*args): raise RuntimeError("unavailable")
c=Context();register(c)
assert len(c.tools)==8
status=json.loads(c.tools["hermes_m365_status"]["handler"]({}))
assert status["ok"] and not status["data"]["configured"] and not status["data"]["writes_enabled"]
read=json.loads(c.tools["hermes_m365_mail"]["handler"]({"action":"get","message_id":"synthetic"}))
assert read["error"]["code"]=="not_configured"
apply=json.loads(c.tools["hermes_m365_apply_write"]["handler"]({"proposal_id":"a"*32}))
assert apply["error"]["code"]=="approval_unavailable"
assert not Path(os.environ["HERMES_HOME"]).exists()
print("PASS: installed wheel outside worktree; 8 native tools; offline status/read refusal/host write gate; no home created.")
"""
    subprocess.run([str(python), "-I", "-c", code], env=env, cwd=temporary, check=True)
