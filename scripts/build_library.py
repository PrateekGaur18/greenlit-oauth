"""Builds library/<app>.json from evidence/<app>.json, with the live agent's own check and write-up steps.

    uv run python -m scripts.build_library github gmail        # or no names for all
"""
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
import anthropic  # noqa: E402

from app import agent, db  # noqa: E402
from app.check import check_claims  # noqa: E402
from scripts.browser_check import recheck  # noqa: E402

ROOT = Path(__file__).parent.parent
APPS = {  # slug: (name, website, setup challenge, other names people type)
    "github": ("GitHub", "https://github.com", "Self-serve setup", []),
    "slack": ("Slack", "https://slack.com", "Marketplace and distribution rules", []),
    "quickbooks": ("QuickBooks", "https://quickbooks.intuit.com", "Production access gate", ["quickbooksonline", "intuit"]),
    "gmail": ("Gmail", "https://mail.google.com", "Review for sensitive permissions", ["googlemail"]),
    "linkedin": ("LinkedIn", "https://linkedin.com", "Partner and product approval", []),
}


def main(names):
    db.init()
    client = anthropic.Anthropic(timeout=300)
    for order, slug in enumerate(APPS):
        if names and slug not in names:
            continue
        name, site, challenge, aliases = APPS[slug]
        raw = json.loads((ROOT / "evidence" / f"{slug}.json").read_text())
        claims = [{k: c.get(k) for k in ("id", "topic", "claim", "label", "url", "quote", "note")} for c in raw["claims"]]
        recheck(check_claims(claims))
        run = f"lib-{slug}"
        db.x("INSERT OR REPLACE INTO runs(id,query,who,status,started) VALUES(?,?,'library','library',0)", run, name)
        meter = agent.Meter(run)
        guide, listing = agent.compose(client, run, meter, {"name": name, "website": site}, claims)
        body = agent.build(name, site, guide, claims, listing, "library", order=order, challenge=challenge,
                           aliases=aliases, cost=round(meter.usd, 2))
        body["checked"] = raw["checked"]
        (ROOT / "library" / f"{slug}.json").write_text(json.dumps(body, indent=1, ensure_ascii=False))
        print(slug, f"${meter.usd:.2f}", {k: sum(c['check'] == k for c in claims) for k in ("found", "found_in_browser", "not_found", "unreadable")})


if __name__ == "__main__":
    main(sys.argv[1:])
