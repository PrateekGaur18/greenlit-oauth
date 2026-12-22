"""Prints recent live runs from the local database: python -m scripts.show_runs [how many]"""
import json
import sqlite3
import sys

db = sqlite3.connect("data/greenlit.db")
for q, st, calls, tok, sec, res in db.execute("SELECT query,status,calls,tokens,round(finished-started),result FROM runs WHERE finished IS NOT NULL ORDER BY finished DESC LIMIT ?", (int(sys.argv[1]),)):
    res = json.loads(res)
    print(f"\n##### {q} | {st} | {sec}s | {calls} calls | {tok} tokens")
    row = db.execute("SELECT body FROM guides WHERE slug=?", (res.get("slug"),)).fetchone()
    if not row:
        print(json.dumps(res, ensure_ascii=False)[:900])
        continue
    g = json.loads(row[0])
    G = g["guide"]
    print(g["model"], "| directory:", g["directory"]["status"], "\n", G["headline"], "\n BLOCK", G["biggest_blocker"])
    for k in ("test", "launch"):
        f = G[k]
        print(" ", k, f["difficulty"], f["hands_on_min_minutes"], f["hands_on_max_minutes"], "|", f["wait_text"], f["wait_source"], "|", f["wait_note"], "|", f["rule"])
    for c in g["claims"]:
        print("   ", c["id"], c["label"], c["check"], "|", c["claim"], "|", c["quote"], "|", c["url"])
    for s in G["steps"]:
        print("  -", s["stage"], s["who"], s["title"])
    print("  UNKNOWN", G["unknowns"], "\n  NEXT", G["next_action"])
