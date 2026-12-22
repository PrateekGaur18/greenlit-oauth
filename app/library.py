"""The reviewed guides, and the names that should open them."""
import json
import re
from pathlib import Path

from .directory import norm, words

LIB = Path(__file__).parent.parent / "library"


def guides():
    out = [{"slug": p.stem, **json.loads(p.read_text())} for p in LIB.glob("*.json")]
    return sorted(out, key=lambda g: g.get("order", 99))


def host(u):
    return re.sub(r"^https?://(www\.)?|[/?#].*$", "", (u or "").strip().lower())


def typed_key(q):
    """What someone typed, ready to match: "https://www.slack.com/x", "slack.com" and "Slack" find the same guide."""
    h = re.fullmatch(r"(?:https?://)?(?:www\.)?([\w-]+(?:\.[\w-]+)+)(?:[/?#]\S*)?", q.strip(), re.I)
    return norm(h[1] if h else q)


def match(name, website=None):
    """("exact" | "close", guide) or (None, None). Exact: the name, slug, website or an alias. Close: a longer name
    that holds a library app's whole name as a word, such as "Intuit QuickBooks". A close match is offered, not assumed."""
    key, site = typed_key(name), norm(host(website))
    close = None
    for g in guides():
        keys = {norm(g["app"]), g["slug"], norm(host(g["website"]))} | set(g.get("aliases", []))
        if key in keys:
            return "exact", g
        if not close and ((site and site in keys) or set(words(g["app"])) <= set(words(name))):
            close = g
    return ("close", close) if close else (None, None)
