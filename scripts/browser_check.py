"""Second look, with a real browser, at pages that come back empty to a plain fetch. Library only."""
import hashlib
import io
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from pypdf import PdfReader

from app.check import assert_public_url, quote_status

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


CACHE = Path("data/pages")  # kept for a day, so a rebuild doesn't reopen every page


def render(url, budget=8000):
    assert_public_url(url)
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (hashlib.sha256(f"{url} {budget}".encode()).hexdigest()[:20] + ".html")
    if f.exists() and time.time() - f.stat().st_mtime < 86400:
        return url, f.read_text()
    with tempfile.TemporaryDirectory() as d:
        try:
            r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={d}", "--timeout=30000",
                                f"--virtual-time-budget={budget}", "--dump-dom", url], capture_output=True, timeout=50)
            page = r.stdout.decode("utf8", "ignore")
            if len(page) > 5000:
                f.write_text(page)
            return url, page
        except subprocess.TimeoutExpired:
            return url, ""


def pdf(url):
    assert_public_url(url)
    return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(httpx.get(url, timeout=30).content)).pages)


def recheck(claims):
    for c in claims:
        if c["check"] == "unreadable" and c["url"].lower().endswith(".pdf"):
            c["check"] = "found_in_reader" if quote_status(pdf(c["url"]), c["quote"]) == "found" else "not_found"
    todo = [c for c in claims if c["check"] == "unreadable"]
    with ThreadPoolExecutor(3) as ex:
        pages = dict(ex.map(render, {c["url"] for c in todo}))
        # Some pages are still loading at the first look. Give those longer before calling a quote missing.
        slow = {c["url"] for c in todo if quote_status(pages[c["url"]], c["quote"]) != "found"}
        pages.update(ex.map(lambda u: render(u, 25000), slow))
    for c in todo:
        s = quote_status(pages[c["url"]], c["quote"])
        c["check"] = "found_in_browser" if s == "found" else s
        if s == "not_found":
            c["label"] = "unconfirmed"
    return claims
