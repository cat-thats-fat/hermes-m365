"""No credential/live fixture material may ship in source or built archives."""

import re
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
skip = {".venv", ".host-venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".git"}
fail = []
for path in root.rglob("*"):
    rel = path.relative_to(root)
    if any(part in skip for part in rel.parts) or not path.is_file():
        continue
    if path.name in {".env", "auth.json", "acceptance.local.json"} or path.suffix in {
        ".pem",
        ".key",
        ".sqlite",
        ".db",
    }:
        fail.append(str(rel))
    if "live-evidence" in rel.parts:
        fail.append(str(rel))
    if path.suffix in {".whl", ".zip"}:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if any(
                    part in {".env", "auth.json", "acceptance.local.json", ".venv", "__pycache__"}
                    for part in Path(name).parts
                ):
                    fail.append(str(rel) + ":" + name)
    if path.suffix in {".py", ".md", ".json", ".yaml", ".toml"} and path.stat().st_size < 1000000:
        # Actual JWT-shaped long token, not synthetic placeholders or token-handling source.
        if re.search(
            r"eyJ[A-Za-z0-9_-]{30,}\.[A-Za-z0-9_-]{30,}\.[A-Za-z0-9_-]{30,}", path.read_text()
        ):
            fail.append(str(rel) + ":JWT")
if fail:
    print("FAIL: sensitive artifact candidates", sorted(set(fail)))
    raise SystemExit(1)
print(
    "PASS: no credential files, real acceptance fixtures, databases or JWT-shaped tokens in deliverable files."
)
