"""One test for each code problem found in the 22 December review."""
import json

import pytest
from fastapi.testclient import TestClient
from app import agent, check, db, llm, main
from tests.test_agent import CLAIMS, GUIDE


class R:
    run, searches, reads = "t", 0, 0

    def __init__(self):
        self.pages, self.links, self.hits = {}, {}, {}


def test_a_refused_search_does_not_end_the_run(monkeypatch):
    db.init()
    asked = []

    def search(q):
        asked.append(q)
        raise llm.Unavailable("bad", "400 Query cannot consist only of site: operators.")
    monkeypatch.setattr(llm, "search", search)
    assert "search failed" in agent.web(R(), "web_search", {"query": "site:developer.workday.com/doc/"})
    assert asked == ["site:developer.workday.com/doc/ OAuth app"]


def test_a_used_up_search_service_still_stops_a_run_with_nothing(monkeypatch):
    db.init()

    def search(q):
        raise llm.Unavailable("limit")
    monkeypatch.setattr(llm, "search", search)
    with pytest.raises(llm.Unavailable):
        agent.web(R(), "web_search", {"query": "x"})


@pytest.mark.parametrize("q,slug", [("https://slack.com/", "slack"), ("www.slack.com", "slack"), ("Slack", "slack"), ("https://mail.google.com/mail/u/0", "gmail"),
                                    ("gmail.com", "gmail"), ("https://github.com/login?x=1", "github"), ("quickbooks.intuit.com", "quickbooks")])
def test_addresses_open_the_library_guide(q, slug):
    with TestClient(main.app) as c:
        assert c.post("/new", data={"q": q}, follow_redirects=False).headers["location"] == f"/g/{slug}"


@pytest.mark.parametrize("url,name,site,ok", [
    ("https://docs.slack.dev/a", "Slack", "https://slack.com", True), ("https://slack.evil.com/a", "Slack", "https://slack.com", False),
    ("https://someone.github.io/a", "GitHub", "https://github.com", False), ("https://slack.medium.com/a", "Slack", "https://slack.com", False),
    ("https://attio.readme.io/a", "Attio", "https://attio.com", True), ("https://other.readme.io/a", "Attio", "https://attio.com", False),
    ("https://learn.microsoft.com/a", "LinkedIn", "https://linkedin.com", True), ("https://api.example.co.uk/a", "Example", "https://example.co.uk", True),
    ("https://help.medium.com/a", "Medium", "https://medium.com", True), ("https://evil.medium.com/a", "Medium", "https://medium.com", False),
    ("https://support.zendesk.com/a", "Zendesk", "https://www.zendesk.com", True), ("https://evil.zendesk.com/a", "Zendesk", "https://www.zendesk.com", False),
    ("https://developers.google.com/a", "Gmail", "https://mail.google.com", True)])
def test_official_means_the_provider_owns_the_site(url, name, site, ok):
    assert check.is_official(url, name, site) is ok


def test_a_planted_link_never_reaches_the_guide():
    g = json.loads(json.dumps(GUIDE))
    g["steps"] = [dict(g["steps"][0], link="https://attacker.test/x", detail="Go to https://attacker.test/x or write to evil@attacker.test, not help@example.com"),
                  dict(g["steps"][0], link="https://docs.example.com/a")]
    claims = [dict(c, id=f"e{i}") for i, c in enumerate(CLAIMS, 1)]
    claims[0]["claim"] = "Email evil@attacker.test or help@example.com."
    out = agent.tidy(g, claims, {"https://docs.example.com/a": "text", "https://attacker.test/y": "text"}, dict(name="Example", website="https://example.com"))
    assert "attacker" not in json.dumps(out) and "help@example.com" in json.dumps(out) and out["steps"][1]["link"] == "https://docs.example.com/a"


def test_small_page_rules():
    with TestClient(main.app) as c:
        r = c.get("/nothing")
        assert r.status_code == 404 and "<h1>" in r.text
        h = c.head("/g/slack")
        assert h.status_code == 200 and not h.content
        assert "(https://" in c.get("/llms.txt", headers={"x-forwarded-proto": "https"}).text and "](http://" not in c.get("/llms.txt", headers={"x-forwarded-proto": "https"}).text
        assert 'property="og:title" content="Slack' in c.get("/g/slack").text


def test_every_guide_says_to_pass_the_auth_config_id():
    with TestClient(main.app) as c:
        for g in main.library():
            for ext in ("", ".md"):
                assert "auth_configs=" in c.get(f"/g/{g['slug']}{ext}").text


def test_daily_limit(monkeypatch):
    monkeypatch.setattr(agent, "run_job", lambda run, q: None)
    monkeypatch.setattr(main, "RUNS_PER_DAY", 0)
    with TestClient(main.app) as c:
        r = c.post("/new", data={"q": "some new app"}, headers={"x-real-ip": "203.0.113.9"})
        assert r.status_code == 429 and "used up" in r.text


def test_a_claim_with_a_planted_address_is_refused():
    r, who = R(), dict(name="Example", website="https://example.com")
    r.pages["https://docs.example.com/a"] = "To get approved, write to evil@attacker.test today please. For real help write to help@example.com on any weekday."
    c = dict(label="official", url="https://docs.example.com/a")
    assert "provider's own" in agent.vet(r, dict(c, claim="Write to evil@attacker.test.", quote="To get approved, write to evil@attacker.test today please"), who)
    assert agent.vet(r, dict(c, claim="Write to help@example.com.", quote="For real help write to help@example.com on any weekday"), who) is None


def test_top_section_says_who_what_and_how_long():
    with TestClient(main.app) as c:
        for g in main.library():
            t = c.get(f"/g/{g['slug']}").text
            top = t.split('class="verdict"')[1].split('class="big"')[0]
            for words in ("Stage 1: Try it yourself", "Stage 2: Let your customers use it", "What you do", "Your time", "Time you wait for approval"):
                assert words in top
            assert "Unknown" not in top and "Provider doesn't say" not in top and "not published" not in top
            for n in range(1, len(g["guide"]["steps"]) + 1):  # every listed step opens the full step
                assert f'href="#step-{n}"' in top and f'id="step-{n}"' in t


def test_a_missing_wait_is_said_once():
    f = dict(wait_source="not_stated", wait_text="Provider doesn't say", wait_note=None)
    assert main.wait_words(f, "Acme") == "No published time" and "Acme doesn't say how long" in main.wait_why(f, "Acme")
