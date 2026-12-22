"""Builds docs/checks.md from the saved review results, so the counts on the page cannot drift.

uv run python -m scripts.make_checks
"""
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent.parent
NAMES = {"github": "GitHub", "gmail": "Gmail", "linkedin": "LinkedIn", "slack": "Slack", "quickbooks": "QuickBooks"}
RESULT = {"confirmed": "Confirmed", "partly": "Corrected", "wrong": "Wrong, corrected", "unverifiable": "Could not verify"}
cell = lambda s: " ".join((s or "").split()).replace("|", "\\|")

rows = json.loads((ROOT / "checks/corrections.json").read_text())
got = Counter(r["result"] for r in rows)
guides = {k: json.loads((ROOT / f"library/{k}.json").read_text()) for k in NAMES}
quotes = Counter(c["check"] for g in guides.values() for c in g["claims"])
found = quotes["found"] + quotes["found_in_browser"]

out = [f"""# What we checked

Guides like these go wrong quietly, so we checked them in three ways. This page shows what held up, what we had to fix and what we still don't know.

| Check | How | Result |
|---|---|---|
| Every quote | Our code reopened each cited page and searched for the exact words | {found} of {found + quotes['not_found']} quotes found, {quotes['found_in_browser']} of them only after opening the page in a real browser |
| {len(rows)} key claims | A separate AI reviewer saw only the claim and its link, not our guide | {got['confirmed']} confirmed, {got['partly']} corrected, {got['wrong']} wrong |
| Real setup attempts | We follow the guide ourselves | """ + (ROOT / "checks/attempts_summary.txt").read_text().strip() + f""" |

**The main lesson: a matching quote is not enough.** All {len(rows)} reviewed claims have a quote that is on the cited page. The reviewer still found {got['partly']} that said too much, usually because we had dropped an exception. So a found quote shows where a claim came from, and it takes a second reader to show that the claim is right.

## Things we learned that changed the guides

- **Slack's biggest limit doesn't show up in your own test.** Your own workspace reads messages at normal speed. Other workspaces get 1 request a minute until the app is Marketplace-approved. The guide names it as the biggest blocker.
- **Composio has two managed Slack apps.** Its docs say Slack approved the Standard one, but that one doesn't receive new-message triggers. Our first draft missed this; the guide now makes it the first decision.
- **LinkedIn's posting permission is self-serve, but its API terms forbid automating posts.** We could not settle where an agent stands, so the guide says to ask LinkedIn first and includes the message.
- **A fresh reader found gaps that we had missed.** Two AI readers got one guide each and nothing else. Both could say where to start, the times, the blocker and the next action. They also showed us that the guides never said the times were only for your own app, and gave no steps for the managed one. Fixing that led us to a step we had missed: your own app is ignored until your code passes its auth config ID.
- **Two Composio pages show different callback URLs.** Every guide says to copy the one in your dashboard instead of printing one.
- **Google says external AI agents must use its MCP servers or gwscli from 1 February 2027.** We could not establish how this applies to calls made through Composio.

## Claim by claim
"""]
for k, name in NAMES.items():
    out.append(f"\n### {name}\n\n| Claim we first wrote | Source | Result | What the reviewer saw | What changed |\n|---|---|---|---|---|")
    for r in rows:
        if r["id"].startswith(k + "-"):
            host = r["url"].split("/")[2].removeprefix("www.")
            out.append(f"| {cell(r['claim'])} | [{host}]({r['url']}) | **{RESULT[r['result']]}** | {cell(r['why'])} | {cell(r['now']) or 'Nothing'} |")
out.append("\n## What we could not find out\n\nEach guide lists these too. We left the gap instead of guessing.")
for k, name in NAMES.items():
    out.append(f"\n### {name}\n\n" + "\n".join(f"- {cell(u)}" for u in guides[k]["guide"]["unknowns"]))
(ROOT / "docs/checks.md").write_text("\n".join(out) + "\n")
print(dict(got), dict(quotes))
