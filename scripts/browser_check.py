"""Second look, with a real browser, at pages that come back empty to a plain fetch. Library only."""
import hashlib
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.check import assert_public_url, quote_status

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


CACHE = Path("data/pages")  # kept for a day, so a rebuild doesn't reopen every page


def render(url):
    assert_public_url(url)
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".html")
    if f.exists() and time.time() - f.stat().st_mtime < 86400:
        return url, f.read_text()
    with tempfile.TemporaryDirectory() as d:
        try:
            r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={d}", "--timeout=12000",
                                "--virtual-time-budget=8000", "--dump-dom", url], capture_output=True, timeout=40)
            page = r.stdout.decode("utf8", "ignore")
            if len(page) > 5000:
                f.write_text(page)
            return url, page
        except subprocess.TimeoutExpired:
            return url, ""


def recheck(claims):
    todo = [c for c in claims if c["check"] == "unreadable"]
    with ThreadPoolExecutor(3) as ex:
        pages = dict(ex.map(render, {c["url"] for c in todo}))
    for c in todo:
        s = quote_status(pages[c["url"]], c["quote"])
        c["check"] = "found_in_browser" if s == "found" else s
        if s == "not_found":
            c["label"] = "unconfirmed"
    return claims
