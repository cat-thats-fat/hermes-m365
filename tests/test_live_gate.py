import subprocess
import sys
from pathlib import Path


def test_live_requires_opt_in():
    script = Path(__file__).resolve().parents[1] / "scripts/verify_live.py"
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=False)
    assert r.returncode == 2
    assert "No network performed" in r.stdout
