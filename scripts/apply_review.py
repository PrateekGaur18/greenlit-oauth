"""Puts a blind reviewer's corrections into evidence/*.json and logs every change in checks/corrections.json."""
import json
import sys
from pathlib import Path

log_path = Path("checks/corrections.json")
log = json.loads(log_path.read_text()) if log_path.exists() else []
for part in sys.argv[1:]:
    for r in json.loads(Path(f"checks/blind_{part}_result.json").read_text()):
        if any(x["id"] == r["id"] for x in log):
            continue
        p = Path("evidence") / f"{r['id'].rsplit('-', 1)[0]}.json"
        d = json.loads(p.read_text())
        c = next(c for c in d["claims"] if c["id"] == r["id"])
        entry = {"id": r["id"], "url": c["url"], "claim": c["claim"], "result": r["result"], "why": r["why"], "now": None}
        if r["result"] in ("partly", "wrong") and r.get("better_wording"):
            c["claim"] = entry["now"] = r["better_wording"]
        elif r["result"] in ("wrong", "cannot_verify"):
            c["label"], entry["now"] = "unconfirmed", "Relabelled unconfirmed"
        p.write_text(json.dumps(d, indent=2, ensure_ascii=False))
        log.append(entry)
log_path.write_text(json.dumps(log, indent=1, ensure_ascii=False))
for x in log:
    if x["now"]:
        print(x["id"], x["result"], "\n  was:", x["claim"], "\n  now:", x["now"])
