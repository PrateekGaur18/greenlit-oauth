"""Builds library/<app>.json from evidence/<app>.json and library/drafts/<app>.json.

    uv run python -m scripts.build_library github gmail        # or no names for all

The drafts were written by Claude Opus 5.6 in Claude Code under the live agent's COMPOSE rules. This script puts them
through the live agent's own code: every quote is looked up on its page, then tidy() applies the rules a model can't override.
"""
import json
import sys
from collections import Counter
from pathlib import Path

from app import agent, directory
from app.check import check_claims
from app.schema import Guide
from scripts.browser_check import recheck

ROOT = Path(__file__).parent.parent
APPS = {  # slug: (name, website, setup challenge, other names people type)
    "github": ("GitHub", "https://github.com", "Self-serve setup", []),
    "slack": ("Slack", "https://slack.com", "Marketplace and distribution rules", []),
    "quickbooks": ("QuickBooks", "https://quickbooks.intuit.com", "Production access gate", ["quickbooksonline", "intuit"]),
    "gmail": ("Gmail", "https://mail.google.com", "Review for sensitive permissions", ["googlemail", "gmailcom", "googlemailcom"]),
    "linkedin": ("LinkedIn", "https://linkedin.com", "Partner and product approval", []),
}


def main(names):
    for order, slug in enumerate(APPS):
        if names and slug not in names:
            continue
        name, site, challenge, aliases = APPS[slug]
        raw = json.loads((ROOT / "evidence" / f"{slug}.json").read_text())
        claims = [{k: c.get(k) for k in ("id", "topic", "claim", "label", "url", "quote", "note")} for c in raw["claims"]]
        recheck(check_claims(claims))
        draft = Guide.model_validate_json((ROOT / "library" / "drafts" / f"{slug}.json").read_text()).model_dump()
        body = agent.build(name, site, agent.tidy(draft, claims), claims, directory.lookup(name), "library",
                           order=order, challenge=challenge, aliases=aliases, model="Claude Opus 5.6, in Claude Code",
                           attempt=raw.get("attempt"))
        body["checked"] = raw["checked"]
        (ROOT / "library" / f"{slug}.json").write_text(json.dumps(body, indent=1, ensure_ascii=False))
        print(slug, dict(Counter(c["check"] for c in claims)), "| test", body["guide"]["test"]["difficulty"],
              "| launch", body["guide"]["launch"]["difficulty"], "|", body["guide"]["launch"]["wait_text"], body["guide"]["launch"]["wait_source"])


if __name__ == "__main__":
    main(sys.argv[1:])
