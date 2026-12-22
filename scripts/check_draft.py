"""Checks library/drafts/<app>.json: the right shape, and every evidence id exists."""
import json
import sys
from pathlib import Path

from app.schema import Guide

for slug in sys.argv[1:]:
    g = Guide.model_validate_json(Path(f"library/drafts/{slug}.json").read_text()).model_dump()
    ids = {c["id"] for c in json.loads(Path(f"evidence/{slug}.json").read_text())["claims"]}
    used = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                used.update(v) if k.endswith("evidence") else walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(g)
    print(slug, "ok" if not used - ids else f"unknown ids: {sorted(used - ids)}", "| unused:", " ".join(sorted(ids - used)))
