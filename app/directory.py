"""Composio's managed-OAuth directory: who provides the OAuth app for each toolkit.

A saved copy, so the "do you need your own app?" answer comes from Composio's list, not the model.
"""
import json
import re
from pathlib import Path

_raw = json.loads((Path(__file__).parent / "directory.json").read_text())
SOURCE, FETCHED = _raw["source"], _raw["fetched"]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


_by_name = {}
for t in _raw["toolkits"]:
    _by_name.setdefault(norm(t["name"]), t)
    _by_name.setdefault(norm(t["slug"]), t)


def lookup(name: str) -> dict:
    t = _by_name.get(norm(name))
    if not t:
        return {"status": "not_listed", "url": SOURCE, "fetched": FETCHED}
    return {"status": "managed" if t["managed"] else "bring_your_own", "name": t["name"],
            "url": "https://docs.composio.dev" + t["path"], "fetched": FETCHED}
