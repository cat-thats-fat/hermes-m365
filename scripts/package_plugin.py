"""Build a self-contained native directory; never points sys.path at a worktree."""

import shutil
import tomllib
from pathlib import Path

import yaml

from hermes_m365.catalog import VERSION, manifest

root = Path(__file__).resolve().parents[1]
out = root / "dist" / ("hermes-m365-native-" + VERSION)
if out.exists():
    shutil.rmtree(out)
out.mkdir(parents=True)
shutil.copytree(
    root / "src/hermes_m365",
    out / "hermes_m365",
    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "mcp_server.py"),
)
(out / "__init__.py").write_text(
    'from .hermes_m365.plugin import register\n__all__ = ["register"]\n'
)
meta = manifest()
meta["python_dependencies"] = tomllib.loads((root / "pyproject.toml").read_text())["project"][
    "dependencies"
]
(out / "plugin.yaml").write_text(yaml.safe_dump(meta, sort_keys=False))
shutil.copy(root / "README.md", out / "README.md")
shutil.copy(root / "LICENSE", out / "LICENSE")
shutil.make_archive(str(out), "zip", root_dir=out.parent, base_dir=out.name)
print(out)
