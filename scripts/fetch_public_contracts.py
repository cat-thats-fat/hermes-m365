"""Explicit public-document retrieval only, never Graph or tenant endpoints."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
contracts = json.loads((root / "ops/endpoint-contracts.json").read_text())


def fetch(item):
    operation, row = item
    slug = row["source"].split("/api/", 1)[1].split("?", 1)[0]
    url = (
        "https://raw.githubusercontent.com/microsoftgraph/microsoft-graph-docs-contrib/main/api-reference/v1.0/api/"
        + slug
        + ".md"
    )
    try:
        with urlopen(url, timeout=30) as response:
            data = response.read(300000)
        text = data.decode()
        paths = re.findall(r"^(?:GET|POST|PATCH|PUT|DELETE) /[^\n]+", text, re.M)
        return operation, {
            "url": url,
            "status": "public_document_fetched",
            "sha256": hashlib.sha256(data).hexdigest(),
            "documented_routes": paths,
            "tenant_verified": False,
        }
    except Exception as e:
        return operation, {
            "url": url,
            "status": "fetch_failed",
            "error_type": type(e).__name__,
            "tenant_verified": False,
        }


with ThreadPoolExecutor(8) as executor:
    evidence = dict(executor.map(fetch, contracts.items()))
(root / "ops/public-source-evidence.json").write_text(
    json.dumps(evidence, indent=2, sort_keys=True) + "\n"
)
for op, row in evidence.items():
    print(op + ": " + row["status"])
raise SystemExit(
    0 if all(v["status"] == "public_document_fetched" for v in evidence.values()) else 1
)
