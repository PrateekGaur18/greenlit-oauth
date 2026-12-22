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
found = quotes["found"] + quotes["found_in_browser"] + quotes["found_in_reader"]
full = json.loads((ROOT / "checks/full_review.json").read_text())
all_ = Counter(r["result"] for r in full)
added = sum(len(g["claims"]) for g in guides.values()) - len(full)

nowrong = lambda n: f", {n} wrong" if n else ""
out = [f"""# What was checked

Guides like these go wrong quietly, so they were checked in five ways. This page shows what held up, what had to be fixed and what is still not known. "We" on this page means me and the AI agents I used.

| Check | How | Result |
|---|---|---|
| Every quote | Our code reopened each cited page and searched for the exact words | {found} of {found + quotes['not_found']} quotes found, {quotes['found_in_browser']} of them only after opening the page in a real browser |
| {len(rows)} key claims | A separate AI reviewer saw only the claim and its link, not our guide | {got['confirmed']} confirmed, {got['partly']} said too much and were fixed{nowrong(got['wrong'])} |
| All {len(full)} claims, and every step | Before finishing, five more AI reviewers each took one guide and reopened its sources | {all_['confirmed']} confirmed, {all_['reword']} reworded{nowrong(all_['wrong'])} (the reviewers flagged two about GitHub's form and error message; we reopened the form and kept both, one with a second source added). {all_['cant_confirm']} can't be checked from outside: most are our own setup attempts. The steps had real errors, listed below |
| Real setup attempts | An AI agent followed the guide in a real account. The account owner signed in and accepted the terms | """ + (ROOT / "checks/attempts_summary.txt").read_text().strip() + f""" |
| The live agent, audited | For apps outside the library, an independent AI checker wrote down the facts from the provider's docs, then judged the agent's guide | Before the fixes, the own-app part of all 7 guides was unsafe to follow. After them, 4 of 6 reruns pass. Details below |

**The main lesson: a matching quote is not enough.** All {len(rows)} reviewed claims have a quote that is on the cited page. The reviewer still found {got['partly']} that said too much, usually because we had dropped an exception. So a found quote shows where a claim came from, and it takes a second reader to show that the claim is right.

## The full review: the claims held up better than the steps

We had checked claims closely and steps too little. No claim turned out to be false, but the reviewers found steps that were wrong or missing. We reopened the source for each one, then fixed it:

| Guide | What was wrong or missing | What changed |
|---|---|---|
| All five | Passing the auth config ID sat in a note after the steps. All five first-time readers got stuck there, and a test could pass on Composio's app instead of yours | A box at the start of the steps, with the exact code |
| QuickBooks | The sandbox address ended in /v3, and we said to enter it in the wrong place | Composio's address, entered when you connect |
| QuickBooks | Nothing on the insurance Intuit's terms require, or its ban on using customer data for evaluation and analytics | Both are in the steps |
| Slack | "Choose bot or user" didn't say that each needs a different Composio toolkit | The first step says which is which |
| Slack | "2 to 12 weeks". Slack gives no minimum, and its figures are estimates | "Marketplace review: up to 2 weeks, then up to 10 weeks" |
| Gmail | Composio's default setup asks for full mailbox access, which means Google's long review | The step says to remove it first |
| Gmail | No separate production project, terms of service link or Limited Use statement | All three are in the steps |
| LinkedIn | Step 1 used a form that asks for a client ID, before the step that creates the app | Moved to after you have the ID |
| GitHub | The restricted-organisation test needs a second account and the "repo" scope | Both are in the step |

These fixes added {added} new sourced claims. A separate reviewer checked 22 of them: 18 confirmed, 4 reworded. The live agent changed too: one refused search could end a whole run, and a web page could plant a link or an email address in a guide. Both are fixed and tested.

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
| Sending mail is sensitive. Reading mail, even only headers, is restricted | Google's console sorted all four scopes we tried the same way | **Confirmed** | Now marked Tested |
| Google checks the domains in your redirect addresses | A Composio address put composio.dev on our app's own domain list | **Confirmed** | The step says so. Whether Google accepts it in review is still unknown |
| Add yourself as a test user | Without that, even the app's creator is blocked | **Improved** | The guide says why, and quotes the exact error |
| Don't choose "Personal" as the audience | The form offers only Internal and External. Personal mode is a separate setup | **Corrected** | The step explains the difference |
| Only a person can do the console steps | An agent filled in the forms in a signed-in browser | **Corrected** | Two steps now say an agent can prepare them |

**Where the agent stopped:** at Google's "Access blocked" screen. Agreeing to Google's terms was the owner's decision. We submitted nothing for review, and we have not tested a mailbox connection or Composio.

## Things we learned that changed the guides

- **Slack's biggest limit doesn't show up in your own test.** Your own workspace reads messages at normal speed. Other workspaces get 1 request a minute until the app is Marketplace-approved. The guide names it as the biggest blocker.
- **Composio has two managed Slack apps.** Its docs say Slack approved the Standard one, but that one doesn't receive new-message triggers. Our first draft missed this; the guide now makes it the first decision.
- **LinkedIn's posting scope is self-serve, but its API terms forbid automating posts.** We could not settle where an agent stands, so the guide says to ask LinkedIn first and includes the message.
- **A fresh reader found gaps that we had missed.** Two AI readers got one guide each and nothing else. Both could say where to start, the times, the blocker and the next action. They also showed us that the guides never said the times were only for your own app, and gave no steps for the managed one. Fixing that led us to a step we had missed: your own app is ignored until your code passes its auth config ID.
- **Two Composio pages show different callback URLs.** Every guide says to copy the one in your dashboard instead of printing one.
- **Google says external AI agents must use its MCP servers or gwscli from 1 February 2027.** We could not establish how this applies to calls made through Composio.
"""]
by_claim = ["\n## Claim by claim\n\nThe 35 key claims and the claims reworded in the full review, with what the reviewer saw and what changed."]
for k, name in NAMES.items():
    by_claim.append(f"\n### {name}\n\n| Claim we first wrote | Source | Result | What the reviewer saw | What changed |\n|---|---|---|---|---|")
    for r in rows:
        if r["id"].startswith(k + "-"):
            host = r["url"].split("/")[2].removeprefix("www.")
            by_claim.append(f"| {cell(r['claim'])} | [{host}]({r['url']}) | **{RESULT[r['result']]}** | {cell(r['why'])} | {cell(r['now']) or 'Nothing'} |")
by_claim.append("\n### Reworded in the full review\n\n| Before | Why | Now |\n|---|---|---|")
for r in full:
    if r["result"] == "reword":
        by_claim.append(f"| {cell(r['before'])} | {cell(r['why'])} | {cell(r['now'])} |")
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
out.append("""
## Audit of the live agent, 22 December 2026

After the build, the live agent was audited. It wrote guides for seven app names: six apps outside the library, and "Intuit QuickBooks", a library app typed under another name. For each one, an independent AI checker first wrote down the facts from the provider's own docs, and only then opened the guide.

**Before the fixes: the own-app part of all 7 guides was unsafe to follow**, although most of their facts were real (68 of 103 held fully, 2 were incorrect). What went wrong:

- A review for a marketplace listing was shown as the review before users can connect, in four of the seven (HubSpot, Notion, Intuit QuickBooks, Salesforce).
- "Intuit QuickBooks" got a second, worse guide beside the library's QuickBooks guide.
- A wait was shown that the source does not give as an approval wait. One was the model's own sum of two figures.
- Steps and requirements gave the developer work that Composio does: the token exchange, PKCE and Base64 headers.
- 13 of the 103 facts were about the provider's other products.

**What changed.** These decisions moved from the prompt into code: whether a review gates users, whether a wait is backed by a quote, which facts count, and which steps are the developer's. When the evidence is missing, the guide now says "We could not establish" and rates the stage Medium for now.

**After the fixes: 4 of 6 pass.** Six apps were rerun on a local copy of the site. Checkers that had not seen the fixes judged them: Granola in a first round, the other five in a final round.

| App | Result | What the checker found |
|---|---|---|
| Notion | Pass | The steps match Notion's current pages. The guide stops before choosing capabilities and copying the client ID and secret |
| Workday | Pass | Nothing is false. It never says that each customer's admin must register their own client |
| Salesforce | Pass | It says to set Distribution State to Local, and never says that a Local app cannot be used by a customer's org |
| Granola | Pass | It correctly says there is no OAuth app to register, and names API keys and MCP sign-in instead |
| HubSpot | Fail | The numbered steps describe a way of creating a HubSpot app that HubSpot no longer offers |
| Calendly | Fail | Its top blocker is PKCE, which is not the developer's task here. The checker called this a judgment call |

What this does and does not show:

- No rerun shows a listing review as the gate, and none has a numbered step that is Composio's job.
- Most guides pass the gate question by saying "could not establish", though the answer was on the provider's pages. They are honest, and still thin.
- HubSpot failed because the agent followed the route on Composio's own toolkit page, and HubSpot has since changed it. A guide that rests only on Composio's page now says at the top that the route is not confirmed.
- Calendly failed because PKCE was shown as something the developer must have and as the top blocker. Such lines are now left out, and the guide says it could not confirm how the sign-in exchange is handled.
- **The versions served now were not judged again.** The rules have changed since the last check, and the page was reordered and reworded on 23 December. The later rules also changed the Workday and Salesforce guides after they had passed.
- A smaller free model wrote every rerun. Guides by the larger models were not tested.
- A separate reader asked six "managed app or my own?" questions of the Gmail library guide. It answered 6 of 6 in full, up from 2 of 6 before the fixes. That was measured before the page was reordered.

## Runs on the public site, 23 December 2026

After the page was reordered, the live agent ran five times on the public site: Notion twice, Linear twice, and once from a website address ("linear.app"). All five finished, in 38 to 108 seconds. A smaller free model wrote all five, because the larger models' daily allowance was used up.

- **The first pair showed three faults, now fixed in code.** A rule that named "https://" was cut as if it were a planted link. A blocker told the developer to build token storage, which Composio does. A rejection reason cited a fact that was not about review.
- **The second Notion guide passed an independent check** against the facts saved from Notion's docs: all five criteria, with scores of 4 for accuracy, 3 for completeness and 3 for "usable alone", each out of 5. It says correctly that no review is needed before users connect, and that the Marketplace review is separate. The checker's main complaint: the steps use the labels on Composio's page ("New integration", "Public"), where Notion's form now says "New connection" and "Any workspace".
- **That guide was written under one version of the rules and is served under a later one.** The rules have changed since the run, so it carries the "written before our current checks" note.
- **The Linear guides were not judged by a checker.** None shows a listing review as the gate, a step that is Composio's job, or a wait with no source. All say "We could not establish" on the review question, and mark every step "Only you". Two included a step to turn on client credentials tokens, which a user sign-in does not need. Code now leaves that step out; no run was made after that change. The run from the website address also lists "a paid plan" as a requirement. The Linear page it cites is about workspace admins approving apps, so that requirement looks like a misreading. That is my reading, not a checker's.
""")
out += by_claim  # long reference tables come after the live agent's results, and fold on the page
out.append("\n## What we could not find out\n\nEach guide lists these too. We left the gap instead of guessing.")
for k, name in NAMES.items():
    out.append(f"\n### {name}\n\n" + "\n".join(f"- {cell(u)}" for u in guides[k]["guide"]["unknowns"]))
(ROOT / "docs/checks.md").write_text("\n".join(out) + "\n")
print(dict(got), dict(quotes))
