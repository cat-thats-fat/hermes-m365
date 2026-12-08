import argparse
import json
from pathlib import Path

import yaml

from hermes_m365.catalog import manifest, schemas

p = argparse.ArgumentParser()
p.add_argument("--check", action="store_true")
a = p.parse_args()
root = Path(__file__).resolve().parents[1]
files = {
    root / "hermes_plugin/skills/m365/SKILL.md": (
        root / "src/hermes_m365/skills/m365/SKILL.md"
    ).read_text(),
    root / "hermes_plugin/plugin.yaml": yaml.safe_dump(
        manifest(), sort_keys=False, allow_unicode=True
    ),
    root / "ops/tool-schemas.json": json.dumps(schemas(), indent=2, sort_keys=True) + "\n",
}
failed = False
for path, content in files.items():
    if a.check:
        if not path.exists() or path.read_text() != content:
            print("DRIFT:", path.relative_to(root))
            failed = True
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        print("Generated", path.relative_to(root))
raise SystemExit(1 if failed else 0)
