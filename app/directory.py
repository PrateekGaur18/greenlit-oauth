"""Composio's managed-OAuth directory: who provides the OAuth app for each toolkit.

A saved copy, so the "do you need your own app?" answer comes from Composio's list, not the model.
"""
import json
import re
from pathlib import Path

_raw = json.loads((Path(__file__).parent / "directory.json").read_text())
SOURCE, FETCHED = _raw["source"], _raw["fetched"]
# Words people add to a product's name that are not part of it.
EXTRA = {"api", "apis", "app", "apps", "platform", "crm", "online", "cloud", "inc", "the", "oauth", "software", "com", "io", "ai"}
# Other names for the same product, where no rule could know.
ALIAS = {"googlemail": "gmail", "x": "twitter", "xtwitter": "twitter", "twitterx": "twitter", "mondaycom": "monday",
         "msteams": "microsoft_teams", "office365": "microsoft_365", "googleworkspacemail": "gmail"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


_by_name, _by_slug = {}, {}
for t in _raw["toolkits"]:
    _by_name.setdefault(norm(t["name"]), t)
    _by_name.setdefault(norm(t["slug"]), t)
    _by_slug[t["slug"]] = t


def _inside(small: list[str], big: list[str]) -> bool:
    return any(big[i:i + len(small)] == small for i in range(len(big) - len(small) + 1))


def find(name: str):
    """The toolkit a name means, and how sure we are: ("exact" | "close", toolkit) or (None, None).
    A close match must be the only one. Two candidates mean we don't know, and we say so."""
    key = norm(name)
    if key in ALIAS:
        return "exact", _by_slug[ALIAS[key]]
    if key in _by_name:
        return "exact", _by_name[key]
    w = [x for x in words(name) if x not in EXTRA] or words(name)
    if "".join(w) in _by_name:
        return "close", _by_name["".join(w)]
    # A longer name that holds a toolkit's whole name: "Intuit QuickBooks" holds "QuickBooks".
    for n in range(len(w) - 1, 0, -1):
        hits = {t["slug"]: t for i in range(len(w) - n + 1) for t in [_by_name.get("".join(w[i:i + n]))]
                if t and len("".join(w[i:i + n])) >= 4}
        if len(hits) == 1:
            return "close", next(iter(hits.values()))
        if hits:
            return None, None
    # A shorter name that one toolkit's name holds: "Granola" is inside "Granola MCP" and nothing else.
    if w and len("".join(w)) >= 4:
        hits = {t["slug"]: t for t in _raw["toolkits"] if _inside(w, words(t["name"]))}
        if len(hits) == 1:
            return "close", next(iter(hits.values()))
    return None, None


def lookup(name: str) -> dict:
    how, t = find(name)
    if not t:
        return {"status": "not_listed", "url": SOURCE, "fetched": FETCHED}
    return {"status": "managed" if t["managed"] else "bring_your_own", "name": t["name"], "match": how,
            "url": "https://docs.composio.dev" + t["path"], "fetched": FETCHED}
