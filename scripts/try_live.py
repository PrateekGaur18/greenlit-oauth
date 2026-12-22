"""Sends apps to a running site and reports how each live run went.

uv run python -m scripts.try_live http://localhost:8000 Notion "Zoho CRM"
"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx


def go(site, app):
    t0, first, events, end = time.time(), None, [], None
    with httpx.Client(base_url=site, follow_redirects=False, timeout=300) as c:
        r = c.post("/new", data={"q": app, "again": "1"})
        run = re.search(r"/run/([\w-]+)", r.headers.get("location", ""))
        if not run:
            return {"app": app, "error": f"{r.status_code} {r.headers.get('location') or r.text[:200]}"}
        seen, drops = "0", 0
        while not end and drops < 20:  # reconnect after a dropped connection, as a browser does
            try:
                with c.stream("GET", f"/run/{run[1]}/events", headers={"Last-Event-ID": seen}) as s:
                    for line in s.iter_lines():
                        if line.startswith("id:"):
                            seen = line[3:].strip()
                        if line.startswith("data:"):
                            first = first or time.time() - t0
                            e = json.loads(line[5:])
                            events.append(e)
                            if "status" in e:
                                end = e
                                break
            except httpx.HTTPError:
                drops += 1
                time.sleep(2)
    return {"app": app, "run": run[1], "drops": drops, "first_progress_s": round(first or -1, 1), "total_s": round(time.time() - t0, 1), "end": end, "events": events}


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as ex:
        for o in ex.map(lambda a: go(sys.argv[1], a), sys.argv[2:]):
            ev = o.pop("events", [])
            print(json.dumps(o, ensure_ascii=False))
            for e in ev:
                print("   ", e.get("kind"), "|", str(e.get("text"))[:150])
