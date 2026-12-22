# Greenlit

**Live site:** https://greenlit-oauth-production.up.railway.app

Guides that tell a developer what it takes to get an OAuth app working and approved, plus a live agent that researches any app and writes a new guide while you watch.

Built for Composio's APM, Integrations take-home. It is not a Composio product.

## What it does

- **Library:** GitHub, Slack, Gmail, LinkedIn and QuickBooks. Each guide covers difficulty, your work, the provider's wait, steps, blockers, a message ready to send and one next action.
- **Live agent:** type an app name or website. It reads Composio's own page for the app, then the provider's docs, records claims with quotes, and writes a guide with a permanent link. If the name is another name for a library app, it sends you to the library guide.
- **Checks page** (`/checks`): what we verified, corrected and could not find out.
- **For agents:** every guide also comes as `/g/<app>.md` and `/g/<app>.json`, with an index at `/llms.txt`.

## Run it

You need [uv](https://docs.astral.sh/uv/) and two free keys, neither of which needs a card: [Gemini](https://aistudio.google.com/apikey) and [Tavily](https://app.tavily.com).

```bash
cp .env.example .env    # then add your two keys
uv sync
uv run uvicorn app.main:app --env-file .env --port 8000
```

Open http://localhost:8000. The library works without keys; only the live agent needs them.

```bash
uv run pytest    # no keys or network needed
```

To host it, use the Dockerfile, set the same variables and point `DATA_DIR` at a persistent disk so guides survive a restart.

## Key decisions

- **Test and launch are separate.** Each has its own difficulty, work time and wait.
- **Find, extract, write.** A light model finds the pages, a stronger one pulls out quoted facts, and code refuses any fact whose quote isn't on its page. The guide is then written from those facts only.
- **When the agent is not sure, the guide says so.** Code decides whether a review gates customers. A marketplace or listing review is shown as a separate, optional line. A wait is shown only if a quote about review time states that number. Otherwise the guide says "We could not establish".
- **Web pages are data, not instructions.** Private network addresses are blocked, and runs are limited per person and per day.
- **Free services,** so anyone can run it.

The reasons, and the plan for 100 guides, are in [docs/approach.md](docs/approach.md).

## Limitations

- The library was researched and written by Claude Opus 5.6 in Claude Code. The live agent uses a free Gemini model with less time, so its guides are thinner and no person has reviewed them.
- Free tiers have daily limits. When they run out, the live agent says so and the library keeps working. `python -m scripts.check_allowance` shows which models can still answer.
- Live guides are not listed on the home page. Each stays at its own link, with a "not reviewed" notice.
- A found quote proves where a claim came from, not that the claim is right. See the checks page.
- Pages behind a login can't be read. The guide says so instead of guessing.
- Hands-on times are our estimates.
- Guides go out of date. Each shows the date it was checked.

## Where things are

| Path | What |
|---|---|
| `app/agent.py`, `app/prompts.py` | The live agent |
| `app/check.py` | Page reading, address blocking and quote checking |
| `library/`, `evidence/` | The five guides, and the claims behind them |
| `checks/`, `docs/checks.md` | Review results |
| `scripts/` | Build and recheck the library |
