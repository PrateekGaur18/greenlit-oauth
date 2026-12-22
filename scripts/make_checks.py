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

## Our real setup attempt: GitHub

On 22 December 2026 an AI agent followed our GitHub guide in a real, personal account, with the owner's permission.

| What the guide said | What happened | Result | What changed |
|---|---|---|---|
| You can register an app yourself, and we found no review | The app existed as soon as the form was submitted | **Confirmed** | Now marked Tested |
| For local testing, the port can differ from the registered one | Registered without a port, then asked for port 8799. The sign-in screen opened | **Confirmed** | Now marked Tested |
| Only a person can register the app | An agent filled in the form in a signed-in browser | **Corrected** | The step now says an agent can prepare it and you check it |
| Paste the address as the "callback URL" | The form calls it "Redirect URI", and also offers wildcard matching | **Corrected** | The step uses the words on the form |
| "Get a client secret" | A new app has none until you click "Generate a new client secret" | **Corrected** | The step names the button |
| A wrong address shows "a redirect or callback URL error" | We caused it on purpose and read the exact message | **Improved** | The guide quotes the message, so you can search for it |

**Where the agent stopped:** at the sign-in screen. The account owner has to approve the connection and create the secret. We have not tested the token exchange, the Composio connection or an organisation's approval.

## Our real setup attempt: Gmail

The same day, an agent followed our Gmail guide in a real, personal Google account. The owner agreed to Google's terms.

| What the guide said | What happened | Result | What changed |
|---|---|---|---|
| Nothing about a setting for AI agents | Google's form has a box, "Use this client for an AI-powered agent". Its docs say agents need their own client, and its Workspace MCP servers reject clients without the setting | **We had missed this** | Now part of the client step, with a matching fix under "If you get stuck". Whether a ticked client works with Composio is still untested |
| Sending mail is sensitive. Reading mail, even only headers, is restricted | Google's console sorted all four permissions we tried the same way | **Confirmed** | Now marked Tested |
| Google checks the domains in your redirect addresses | A Composio address put composio.dev on our app's own domain list | **Confirmed** | The step says so. Whether Google accepts it in review is still unknown |
| Add yourself as a test user | Without that, even the app's creator is blocked | **Improved** | The guide says why, and quotes the exact error |
| Don't choose "Personal" as the audience | The form offers only Internal and External. Personal mode is a separate setup | **Corrected** | The step explains the difference |
| Only a person can do the console steps | An agent filled in the forms in a signed-in browser | **Corrected** | Two steps now say an agent can prepare them |

**Where the agent stopped:** at Google's "Access blocked" screen. Agreeing to Google's terms was the owner's decision. We submitted nothing for review, and we have not tested a mailbox connection or Composio.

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
live = json.loads((ROOT / "checks/live/result.json").read_text())
n = Counter(r["result"] for r in live)
runs = json.loads((ROOT / "checks/live/runs.json").read_text())
out.append(f"""
## Live agent runs

Real runs on apps outside the library, on free services. First progress showed in under a second each time.

| App typed | Why we chose it | What happened | Time | Model calls |
|---|---|---|---|---|
""" + "\n".join(f"| {r['app']} | {r['why']} | {r['what']} | {r['seconds']} s | {r['calls']} |" for r in runs) + f"""

The separate reviewer then checked {len(live)} claims from the Front and Mercury guides: {n['confirmed']} confirmed, {n['partly']} said slightly too much, {n['wrong']} wrong. It also found a rule that the Front guide had missed, on how AI agents may connect. The agent now looks for such rules on every app.

**What early runs got wrong, and what we changed**

- The first version read one page and stopped at five facts. We split the work into three steps.
- It named a contact address that Pipedrive's page doesn't show. The page hides the real one, and the model had filled the gap. Code now restores hidden addresses and refuses any address that isn't on the page.
- It labelled a blog as an official source. Code now decides that from the page's address.
- It said OpenWeather has no OAuth on the strength of another company's blog. It must now open the provider's own pages first.
- On the public site, Google's stronger free models were overloaded. One run failed and the next took 220 seconds. The agent now tries other models, stops waiting for slow ones, and labels a guide written by a lighter model.
- That lighter model turned "we found no review rule" into "Easy, 0 minutes". Code now never rates a launch Easy unless the evidence says something about review.
""")
out.append("\n## What we could not find out\n\nEach guide lists these too. We left the gap instead of guessing.")
for k, name in NAMES.items():
    out.append(f"\n### {name}\n\n" + "\n".join(f"- {cell(u)}" for u in guides[k]["guide"]["unknowns"]))
(ROOT / "docs/checks.md").write_text("\n".join(out) + "\n")
print(dict(got), dict(quotes))
