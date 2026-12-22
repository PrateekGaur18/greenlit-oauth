"""Reopens every cited page and looks for the quoted words. Code decides this, not the model."""
import html
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx

UA = "Mozilla/5.0 (compatible; GreenlitSourceCheck/1.0)"
MAX_BYTES = 4_000_000


class Blocked(Exception):
    pass


def _public(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    a = getattr(a, "ipv4_mapped", None) or a
    return a.is_global and not a.is_multicast


def assert_public_url(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.port not in (None, 80, 443):
        raise Blocked("only plain public web addresses are allowed")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise Blocked("address does not resolve")
    if not infos or not all(_public(i[4][0]) for i in infos):
        raise Blocked("private network address")


def fetch(url: str, timeout: float = 12) -> str:
    with httpx.Client(timeout=timeout, headers={"User-Agent": UA}, trust_env=False) as c:
        for _ in range(6):
            assert_public_url(url)
            with c.stream("GET", url) as r:
                # Check the address we really connected to, in case DNS changed after the check above.
                s = r.extensions.get("network_stream")
                peer = s.get_extra_info("server_addr") if s else None
                if not peer or not _public(peer[0]):
                    raise Blocked("private network address")
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                r.raise_for_status()
                buf = b""
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_BYTES:
                        break
                return buf.decode(r.encoding or "utf-8", "ignore")
    raise Blocked("too many redirects")


def _squash(s: str) -> str:
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return re.sub(r"[\W_]+", "", html.unescape(s).lower())


def page_text(raw: str) -> str:
    body = re.sub(r"<(script|style|svg|noscript)\b[\s\S]*?</\1>", " ", raw, flags=re.I)
    body = re.sub(r"</?(p|div|li|tr|h[1-6]|br|section|table|ul|ol|pre)\b[^>]*>", "\n", body, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\xa0]+", " ", text)).strip()


def quote_status(raw: str, quote: str) -> str:
    """found | not_found | unreadable"""
    body = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", raw, flags=re.I)
    visible = _squash(re.sub(r"<[^>]+>", "", body))
    parts = [_squash(p) for p in re.split(r"\.\.\.|…", quote)]
    parts = [p for p in parts if len(p) >= 8]
    if not parts:
        return "not_found"
    everything = _squash(re.sub(r"<[^>]+>", "", raw))  # includes text that pages keep inside scripts
    if all(p in visible for p in parts) or all(p in everything for p in parts):
        return "found"
    return "unreadable" if len(visible) < 600 else "not_found"


def check_claims(claims: list[dict], reader=None) -> list[dict]:
    """Adds `check` to each claim and removes the source label when the quote is not on the page.
    `reader` gets a second try at pages that come back empty because scripts build them."""
    from concurrent.futures import ThreadPoolExecutor

    def get(u):
        try:
            return u, fetch(u)
        except Exception:
            return u, None

    urls = {c["url"] for c in claims if c.get("url")}
    with ThreadPoolExecutor(8) as ex:
        pages = dict(ex.map(get, urls))
    for c in claims:
        if c["label"] in ("unknown", "estimate", "tested"):
            c["check"] = "not_applicable"
        elif not c.get("url") or not c.get("quote"):
            c["check"], c["label"] = "no_source", "unconfirmed"
        elif pages.get(c["url"]) is None:
            c["check"] = "unreadable"
        else:
            c["check"] = quote_status(pages[c["url"]], c["quote"])
    if reader:
        again = {u: reader(u) for u in {c["url"] for c in claims if c["check"] == "unreadable"}}
        for c in claims:
            if c["check"] == "unreadable" and again[c["url"]]:
                s = quote_status(again[c["url"]], c["quote"])
                c["check"] = "found_in_reader" if s == "found" else s
    for c in claims:
        if c["check"] == "not_found":
            c["label"] = "unconfirmed"
    return claims
