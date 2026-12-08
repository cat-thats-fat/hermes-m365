import subprocess
import sys
from pathlib import Path

raise SystemExit(
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name("write_manifest.py")), "--check"], check=False
    ).returncode
)
