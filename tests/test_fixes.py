"""One test for each problem in the 22 December product audit (private issue numbers I-01 to I-21).
The fixtures are the guides the agent really wrote that day, so each test starts from a real failure."""
import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app import agent, db, directory, library, main
from tests.test_agent import CLAIMS, GUIDE, OK, PAGE, call, go, said  # noqa: F401 (go is a fixture)

FIX = Path(__file__).parent / "fixtures"


def old(name):
    """A guide written before the rules, put through them the way the site does when it serves one."""
    b = json.loads((FIX / f"{name}.json").read_text())
    agent.live_rules(b["guide"])
    agent.enforce(b["guide"], b["claims"])
    return b["guide"]


# I-02: another name for the same app
@pytest.mark.parametrize("name,site,how,slug", [
    ("Intuit QuickBooks", "https://quickbooks.intuit.com", "close", "quickbooks"), ("QuickBooks Online", None, "exact", "quickbooks"),
    ("Google Mail", None, "exact", "gmail"), ("GitHub", "https://github.com", "exact", "github"), ("GitHub Copilot", None, "close", "github"),
    ("HubSpot", "https://hubspot.com", None, None), ("Slackbot", None, None, None)])
def test_another_name_finds_the_library_guide(name, site, how, slug):
    got, g = library.match(name, site)
    assert got == how and (g or {}).get("slug") == slug


@pytest.mark.parametrize("name,status,toolkit", [
    ("Intuit QuickBooks", "managed", "QuickBooks"), ("HubSpot CRM", "managed", "HubSpot"), ("Google Mail", "managed", "Gmail"),
    ("Salesforce Platform", "managed", "Salesforce"), ("Microsoft Outlook", "managed", "Outlook"), ("Granola", "bring_your_own", "Granola MCP"),
    ("Workday", "bring_your_own", "Workday"), ("Google", "not_listed", None), ("Microsoft", "not_listed", None), ("Some Unknown App", "not_listed", None)])
def test_composio_list_is_matched_by_more_than_the_exact_name(name, status, toolkit):
    d = directory.lookup(name)
    assert d["status"] == status and d.get("name") == toolkit


def test_every_toolkit_still_finds_itself_and_a_loose_match_is_marked():
    for t in directory._raw["toolkits"]:
        assert directory.find(t["name"]) == ("exact", directory._by_name[directory.norm(t["name"])])
    assert directory.lookup("Intuit QuickBooks")["match"] == "close" and directory.lookup("QuickBooks")["match"] == "exact"


def test_agent_stops_at_a_library_app_instead_of_writing_a_second_guide(go):
    who = {**OK, "name": "Intuit QuickBooks", "website": "https://quickbooks.intuit.com"}
    before = db.q("SELECT count(*) n FROM guides")[0]["n"] if db.q("SELECT name FROM sqlite_master WHERE name='guides'") else 0
    r, res, seen = go("dup", [[call("identify", **who)]] * 2, query="intuit qb")
    assert r["status"] == "library" and res["guide"] == "quickbooks" and len(seen) == 1  # no reading or writing was paid for
    assert db.q("SELECT count(*) n FROM guides")[0]["n"] == before
    r, res, _ = go("dup2", [[call("identify", **{**who, "name": "QuickBooks"})]] * 2, query="qb accounting")
    assert r["status"] == "library" and res["slug"] == "quickbooks"                       # an exact match goes straight there
    with TestClient(main.app) as c:
        assert "looks like QuickBooks" in c.get("/run/dup").text
        assert c.get("/run/dup2", follow_redirects=False).headers["location"] == "/g/quickbooks"
        page = c.post("/new", data={"q": "Intuit QuickBooks"})                              # and typing it costs no run at all
        assert page.status_code == 200 and "looks like QuickBooks" in page.text and "/g/quickbooks" in page.text


def test_not_matched_is_said_as_not_matched():
    g = {"app": "Zzz", "directory": directory.lookup("Zzz")}
    assert main.own_app(g).startswith("We could not match this name")
    assert "closest name" in main.own_app({"app": "Intuit QuickBooks", "directory": directory.lookup("Intuit QuickBooks")})


# I-01 and I-07: the customer gate, and waits held to their quotes
def test_a_marketplace_review_is_not_shown_as_the_wait_for_customers():
    g = old("notion")
    assert g["launch"]["wait_text"] == "Provider doesn't say" and g["launch"]["wait_min_days"] is None
    assert "5-10" in g["customer_gate"]["listing_review"] and "Marketplace" in g["customer_gate"]["listing_review"]
    assert g["customer_gate"]["review_before_customers"] == "not_found" and g["unknowns"][0].startswith("What you must pass")


def test_a_number_the_agent_added_up_is_not_an_official_wait():
    g = old("intuitqb")
    assert "66" not in json.dumps(g["launch"]) and g["launch"]["wait_source"] == "not_stated" and g["launch"]["difficulty"] == "Medium"


def test_a_start_up_delay_is_not_a_review_wait():
    assert "15 minutes" not in old("salesforce")["test"]["wait_text"]


CL = [dict(id="e1", topic="review_wait", label="official", claim="Review takes 10 business days.", quote="reviewed within ten business days"),
      dict(id="e2", topic="review_trigger", label="official", claim="Every app is reviewed before outside users can connect.", quote="q"),
      dict(id="e3", topic="limit", label="official", claim="An unlisted app can be installed in any workspace without a review, up to 25 accounts.", quote="q"),
      dict(id="e4", topic="review_wait", label="official", claim="Marketplace listing review takes 5 to 10 business days.", quote="q"),
      dict(id="e5", topic="cost", label="official", claim="The API is free.", quote="q")]


def gated(answer, evidence, wait="10 business days", cites=("e1",), **more):
    fin = dict(difficulty="Hard", rule="r", hands_on_min_minutes=10, hands_on_max_minutes=20, hands_on_basis="b", wait_min_days=14, wait_max_days=14,
               wait_text=wait, wait_note=None, wait_source="official", evidence=list(cites))
    gate = {**dict(review_before_customers=answer, what="w", unlisted_limits="", listing_review="", evidence=evidence), **more}
    return agent.enforce(dict(test={**fin, "wait_source": "no_review", "wait_text": "None"}, launch=fin, customer_gate=gate, unknowns=[]), CL)


def test_gate_answers_are_held_to_the_evidence():
    assert gated("yes", ["e2"])["launch"]["wait_text"] == "10 business days"                         # a real gate with a real time stands
    assert gated("yes", ["e2"], wait="3 weeks")["launch"]["wait_source"] == "not_stated"             # a number no quote states
    assert gated("yes", ["e2"], cites=("e5",))["launch"]["wait_source"] == "not_stated"              # a quote that is not about review time
    assert gated("yes", ["e4"])["customer_gate"]["review_before_customers"] == "not_found"           # only a listing review was cited
    assert gated("yes", ["e1"])["customer_gate"]["review_before_customers"] == "not_found"           # a review is described, nothing says it blocks customers
    onpage = [dict(c, url="https://developers.example.com/docs/api/app-marketplace-listing-requirements") if c["id"] == "e2" else c for c in CL]
    g = dict(test=dict(wait_source="no_review", wait_text="x"), launch=dict(difficulty="Hard", rule="r", wait_text="10 business days", wait_source="official", evidence=["e1"]),
             customer_gate=dict(review_before_customers="yes", what="w", unlisted_limits="", listing_review="", evidence=["e2"]), unknowns=[])
    assert agent.enforce(g, onpage)["customer_gate"]["review_before_customers"] == "not_found"       # the proof sits on a marketplace listing page
    g = gated("yes", ["e2"], wait="5 to 10 business days", cites=("e4",))
    assert g["launch"]["wait_source"] == "not_stated"                                                # a listing time is not the gate's time
    g = gated("no", ["e3"], cites=("e4",), wait="5 to 10 business days")
    assert g["launch"]["wait_text"] == "No review needed" and g["launch"]["difficulty"] == "Medium" and "5 to 10" in g["customer_gate"]["listing_review"]
    assert gated("no", ["e5"])["customer_gate"]["review_before_customers"] == "not_found"            # "no" needs a claim that says so
    assert gated("no", [])["launch"]["wait_text"] == "Provider doesn't say"
    assert gated("no", ["e3"], unlisted_limits="Up to 25 accounts.")["customer_gate"]["unlisted_limits"] == "Up to 25 accounts."
    assert gated("no", ["e3"], unlisted_limits="Up to 100 accounts.")["customer_gate"]["unlisted_limits"] == ""   # a limit no quote states


# I-03 and I-06: the right part of the docs
def other(n):
    return [dict(topic="limit", claim=f"The assistant product has feature {i}.", label="official", url="https://docs.example.com/a",
                 quote="Ordinary words to fill the page out", about="other") for i in range(n)]


def test_off_topic_facts_are_left_out_and_do_not_count(go):
    replies = [[call("identify", **OK)], said("done"), said("done"), said("done"), said(dict(claims=CLAIMS[:3] + other(6))), said(dict(claims=CLAIMS[:3] + other(6)))]
    r, res, _ = go("offtopic", replies)
    assert r["status"] == "failed" and "too little" in res["message"]
    notes = [json.loads(e["body"])["text"] for e in db.q("SELECT body FROM events WHERE run='offtopic'")]
    assert any("not about setting up an OAuth app" in n for n in notes)


def test_facts_with_no_app_to_register_do_not_become_an_oauth_guide(go):
    keys = [dict(topic="step", claim=f"Fact {i}: every new app is reviewed.", label="official", url="https://docs.example.com/a", quote="Every new app is reviewed") for i in range(5)]
    r, res, _ = go("keys", [[call("identify", **OK)], said("done"), said("done"), said("done"), said(dict(claims=keys)), said(dict(claims=keys))])
    assert r["status"] == "no_oauth" and "no way for an outside developer to register an OAuth app" in res["reason"]
    with TestClient(main.app) as c:
        assert "We found no way to register an OAuth app with Example" in c.get("/run/keys").text


def test_composio_page_is_read_first_and_its_facts_are_labelled(go, monkeypatch):
    theirs = "https://docs.composio.dev/toolkits/workday"
    fact = dict(topic="step", claim="Composio says to register an API client in your own tenant.", label="official", url=theirs, quote="Create an OAuth app to get a client ID")
    r, res, seen = go("wd", [[call("read_page", url="https://docs.example.com/a")], [call("identify", **{**OK, "name": "Workday", "website": "https://workday.com"})], said("done"), said("done"), said("done"),
                             said(dict(claims=CLAIMS + [fact])), said(dict(claims=CLAIMS + [fact])), said(GUIDE)], query="Workday")
    reads = [json.loads(e["body"]) for e in db.q("SELECT body FROM events WHERE run='wd' ORDER BY n")]
    assert next(e for e in reads if e["kind"] == "read")["url"] == theirs                      # before any provider page
    assert "Its own page for Workday" in json.dumps(seen[0][1])                                   # and the finder is shown it
    g = json.loads(db.q("SELECT body FROM guides WHERE slug=?", res["slug"])[0]["body"])
    assert [c["label"] for c in g["claims"] if c["url"] == theirs] == ["composio"] and g["rules"] == agent.RULES
    with TestClient(main.app) as c:
        assert "Composio's own page for Workday says:" in c.get(f"/g/{res['slug']}").text
        assert "Composio's own page for Workday says:" in c.get(f"/g/{res['slug']}.md").text


# I-08, I-09, I-12: steps
def test_composios_own_work_is_not_listed_as_the_developers_steps():
    for name in ("notion", "workday", "calendly"):
        text = " | ".join(s["title"] + " " + s["detail"] for s in old(name)["steps"] if s["who"] == "agent").lower()
        assert "base64" not in text and "exchange" not in text and "refresh token" not in text, name
    assert old("notion")["own_app_advice"] == ""          # the page answers "do you need your own app?" from Composio's list


def test_copying_the_redirect_url_comes_before_creating_the_app():
    titles = [s["title"] for s in old("calendly")["steps"]]
    assert titles.index("Copy Redirect URL") < titles.index("Create OAuth App")


# I-10: example addresses are not cut out of sentences
def test_example_addresses_survive_the_link_rule():
    g = json.loads((FIX / "calendly.json").read_text())["guide"]
    g["headline"] = "Use http://localhost:1234/callback for testing, never https://evil.example.net.attacker.io/x or https://bad.io/y."
    agent.only_known_sites(g, {}, dict(name="Calendly", website="https://calendly.com"))
    assert "http://localhost:1234/callback" in g["headline"] and g["headline"].count("[link removed") == 2


# I-14, I-21, I-16, I-05, I-04, I-18: what the pages show
def test_pages_show_the_fixes(monkeypatch):
    db.init()
    body = json.loads((FIX / "calendly.json").read_text())
    db.x("INSERT OR REPLACE INTO guides(slug, body, created) VALUES('calendly-old', ?, 0)", json.dumps(body))
    with TestClient(main.app) as c:
        web, md, home = c.get("/g/calendly-old"), c.get("/g/calendly-old.md").text, c.get("/").text
        assert "No extra steps found for this stage" in web.text and '<ol class="todo"></ol>' not in web.text       # I-14
        assert "written before our current checks" in web.text and "using a smaller model" in web.text       # I-05, and old guides say so
        assert "Not necessarily. Composio already provides an OAuth app for Calendly" in md                          # I-21
        assert "Your time and effort (our estimate)" in md and main.REDIRECTS[0] in md and main.REDIRECTS[1] in web.text       # I-16
        assert "error code 7800" in web.text and "may not be approved for the managed app" in md                                       # I-11
        assert "Before your users can connect" in web.text and "We could not establish" in web.text                  # I-01
        assert "Recently written by the agent" not in home                                                          # I-04
        for h in ("content-security-policy", "x-content-type-options", "x-frame-options", "referrer-policy"):        # I-18
            assert h in web.headers and h in home.lower() or h in web.headers
        lib = c.get("/g/gmail")
        assert "Before your users can connect" in lib.text and "error code 7800" in lib.text


def test_an_old_guide_is_not_offered_as_current(monkeypatch):
    db.init()
    monkeypatch.setattr(agent, "run_job", lambda run, q, anyway=False: None)
    db.x("INSERT OR REPLACE INTO runs(id,query,who,status,result,started,finished) VALUES('o1','oldapp','x','done',?,0,strftime('%s','now'))", json.dumps({"slug": "oldapp-1", "app": "Oldapp"}))
    db.x("INSERT OR REPLACE INTO runs(id,query,who,status,result,started,finished) VALUES('o2','newapp','x','done',?,0,strftime('%s','now'))", json.dumps({"slug": "newapp-1", "app": "Newapp", "rules": agent.RULES}))
    with TestClient(main.app) as c:
        assert c.post("/new", data={"q": "oldapp"}, follow_redirects=False).status_code == 303     # a fresh run, not the old guide
        assert "already have a recent guide" in c.post("/new", data={"q": "newapp"}).text


# I-17: private addresses typed without http
@pytest.mark.parametrize("q", ["10.0.0.1", "localhost:8021", "127.0.0.1:8000/x", "192.168.1.1"])
def test_bare_private_addresses_are_refused_not_searched(go, q):
    r, res, seen = go("priv", [], query=q)
    assert r["status"] == "failed" and "can't open that address" in res["message"] and not seen


# I-05: which models can answer this morning
def test_allowance_script_names_the_models_that_are_used_up(monkeypatch):
    from app import llm
    from scripts import check_allowance

    def fake(model, *a, **k):
        if model in agent.WRITERS:
            raise llm.Unavailable("limit", "Quota exceeded: requests per day")
        return {}
    monkeypatch.setattr(llm, "gemini", fake)
    rows = dict((m, s) for m, s, _ in check_allowance.check())
    assert all(rows[m] == "used up for today" for m in agent.WRITERS) and all(rows[m] == "ready" for m in agent.READERS)


# The four names from the audit, end to end with scripted AI replies
@pytest.mark.parametrize("typed,toolkit", [("HubSpot CRM", "HubSpot"), ("Salesforce Platform", "Salesforce")])
def test_a_longer_name_gets_the_right_composio_status(go, typed, toolkit):
    rid = "n" + toolkit.lower()
    r, res, _ = go(rid, [[call("read_page", url="https://docs.example.com/a")], [call("identify", **{**OK, "name": typed, "website": "https://example.com"})],
                         said("done"), said("done"), said("done"), said(dict(claims=CLAIMS)), said(dict(claims=CLAIMS)), said(GUIDE)], query=typed)
    g = json.loads(db.q("SELECT body FROM guides WHERE slug=?", res["slug"])[0]["body"])
    assert g["directory"]["status"] == "managed" and g["directory"]["name"] == toolkit and g["directory"]["match"] == "close"
    with TestClient(main.app) as c:
        text = c.get(f"/g/{res['slug']}.md").text
        assert f"Composio already provides an OAuth app for {toolkit}" in text and "closest name in Composio's list" in text


@pytest.mark.parametrize("typed,where", [("Google Mail", "/g/gmail"), ("google mail", "/g/gmail"), ("QuickBooks Online", "/g/quickbooks")])
def test_other_names_of_library_apps_open_the_library_guide(typed, where):
    with TestClient(main.app) as c:
        assert c.post("/new", data={"q": typed}, follow_redirects=False).headers["location"] == where


# Round two, from the checker's verdict on the reruns: guesses and unused facts
def test_a_step_with_no_source_is_removed_and_the_gap_is_said():
    b = json.loads((FIX / "hubspot.json").read_text())
    g = copy.deepcopy(b["guide"])
    g["steps"] = [dict(title="Configure redirect URL in Composio", detail="Copy the OAuth redirect URL from your Composio dashboard.", stage="test", who="you", link=None, evidence=[]),
                  dict(title="Create app in the portal", detail="Navigate to the App Listings menu to create a new app.", stage="test", who="you", link=None, evidence=[]),
                  dict(title="Define scopes", detail="Select the scopes.", stage="test", who="you", link=None, evidence=[b["claims"][0]["id"]])]
    agent.enforce(g, b["claims"])
    assert [s["title"] for s in g["steps"]] == ["Configure redirect URL in Composio", "Define scopes"]
    assert agent.NO_PATH in g["unknowns"]


def test_evidence_list_holds_only_what_the_guide_cites():
    b = json.loads((FIX / "salesforce.json").read_text())
    agent.enforce(b["guide"], b["claims"])
    kept = agent.cited(b["guide"], b["claims"])
    assert 0 < len(kept) < len(b["claims"]) and all(c["id"] in json.dumps(b["guide"]) for c in kept)


def test_stage_one_never_shows_a_missing_approval_time():
    g = gated("yes", ["e2"])
    assert g["test"]["wait_text"] == "No review found for this stage"


# Fail safe, after two rounds: the two guides the second checker still failed
def test_composios_work_is_not_a_requirement_or_the_biggest_blocker():
    g = gated("not_found", [])
    g.update(biggest_blocker="Required Proof Key for Code Exchange (PKCE) implementation.", biggest_blocker_evidence=["e1"],
             prerequisites=[dict(item="PKCE (S256) implementation", why="Every OAuth app must use PKCE.", stage="test", evidence=["e1"]),
                            dict(item="Developer account", why="Needed to register.", stage="test", evidence=["e1"])],
             blockers=[dict(see="Token errors", do="Verify your app implements PKCE using the S256 method.", contact=None, evidence=["e1"])])
    agent.enforce(g, CL)
    assert [p["item"] for p in g["prerequisites"]] == ["Developer account"] and g["blockers"] == []
    assert g["biggest_blocker"] == "We could not establish the biggest blocker." and agent.NOT_YOURS in g["unknowns"]


def test_a_route_only_composio_gives_is_flagged_at_the_top():
    claims = CL + [dict(id="e9", claim="Create a developer account and click Create App.", quote="q", url="https://docs.composio.dev/toolkits/x", topic="step", label="composio", status="found", about="oauth_app")]
    step = lambda ev: dict(title="Create a new app", detail="Click Create App in the developer portal.", stage="test", who="you", link=None, evidence=ev)
    g = gated("not_found", []); g["steps"] = [step(["e9"])]; g["next_action"] = "Create a developer account."
    agent.enforce(g, claims)
    assert g["next_action"] == agent.CHECK_FIRST and agent.OLD_ROUTE in g["unknowns"]
    g = gated("not_found", []); g["steps"] = [step(["e9", "e1"])]; g["next_action"] = "Create a developer account."
    agent.enforce(g, claims)
    assert g["next_action"] == "Create a developer account." and agent.OLD_ROUTE not in g["unknowns"]   # the provider's own page backs it


def test_an_unknown_blocker_is_not_tagged_as_our_estimate():
    b = json.loads((FIX / "calendly.json").read_text())
    b["guide"].update(biggest_blocker="Required Proof Key for Code Exchange (PKCE) implementation.", biggest_blocker_evidence=[])
    db.x("INSERT OR REPLACE INTO guides(slug, body, created) VALUES('cal-ff0001', ?, 0)", json.dumps(dict(b, rules=0)))
    with TestClient(main.app) as c:
        md, web = c.get("/g/cal-ff0001.md").text, c.get("/g/cal-ff0001").text
    assert "We could not establish the biggest blocker.\n" in md and "biggest blocker. (our estimate)" not in md
    assert "We could not establish the biggest blocker.</p>" in web


# Fit check, 23 December: the answer a developer needs first comes first, and long parts fold away
def test_guide_opens_with_the_own_app_answer_and_folds_the_long_parts():
    with TestClient(main.app) as c:
        web, md = c.get("/g/gmail").text.split("<main>")[1], c.get("/g/gmail.md").text
        checks, approach = c.get("/checks").text, c.get("/approach").text
    assert web.index("Do you need your own app?") < web.index("what it takes, in two stages") < web.index("six weeks")
    assert md.index("## Do you need your own app?") < md.index("what it takes, in two stages")
    for words in ("Show the 6 steps for stage 2", '<details class="fold" id="evidence">', "When the managed app stops being enough (4 cases)", "more problems and fixes"):
        assert words in web, words
    assert "error code 7800" in web and "custom auth config" in web and "connected account" in web     # folded, not removed
    assert "authorization code" in web and "sign-in code" not in web and "Let your users connect" in web
    assert 'id="gmail-06"' in web                                                                       # sources stay on the page for links to reach
    assert checks.count('<details class="fold">') == 2 and "Audit of the live agent" in checks and approach.count('<details class="fold">') == 1


def test_an_open_gate_uses_plain_headings_and_says_could_not_establish_once():
    with TestClient(main.app) as c:
        gh = c.get("/g/github").text
    assert "What to prepare" in gh and "What can still block you" in gh and "Why apps get rejected" not in gh
    g = gated("not_found", [])
    said = json.dumps(g)
    assert said.count("could not establish") == 1 and "See Approval below" in g["launch"]["wait_note"]


# From the live runs of 23 December (Notion and Linear, written by the smaller model)
def test_a_bare_scheme_inside_a_rule_is_not_a_planted_link():
    g = {"steps": [], "biggest_blocker": "The name must not contain http:// or https://. See https://evil.test/x for more."}
    agent.only_known_sites(g, {"https://linear.app/developers": "text"}, {"name": "Linear", "website": "https://linear.app"})
    assert "must not contain http:// or https://." in g["biggest_blocker"] and "evil.test" not in g["biggest_blocker"]


def test_storing_tokens_is_not_shown_as_the_developers_blocker():
    by = {"e1": {"label": "official", "topic": "blocker"}}
    g = {"steps": [], "unknowns": [], "prerequisites": [], "biggest_blocker": "A name rule.", "next_action": "x",
         "blockers": [{"see": "Need to securely store tokens", "do": "Implement server-side storage for access and refresh tokens.", "contact": None, "evidence": ["e1"]},
                      {"see": "Refresh token expired after 30 days", "do": "Ask the user to reconnect.", "contact": None, "evidence": ["e1"]}]}
    agent.fail_safe(g, by)
    assert [b["see"] for b in g["blockers"]] == ["Refresh token expired after 30 days"] and agent.NOT_YOURS in g["unknowns"]


def test_a_rejection_reason_needs_a_fact_about_the_review():
    by = {"e1": {"label": "official", "topic": "blocker"}, "e2": {"label": "official", "topic": "rejection"}}
    g = {"steps": [], "unknowns": [], "prerequisites": [], "blockers": [], "approval_submit": [{"text": "A demo video.", "evidence": ["e1"]}],
         "approval_rejections": [{"text": "Improper security.", "evidence": ["e1"]}, {"text": "Trademark problems.", "evidence": ["e2"]}]}
    agent.sourced_only(g, by)
    assert [r["text"] for r in g["approval_rejections"]] == ["Trademark problems."] and g["approval_submit"] == []


def test_an_old_guide_lists_each_open_question_once_in_todays_words():
    g = gated("not_found", [])
    g["unknowns"] = ["What a developer must pass before customers can connect.", "Whether the provider reviews an app before customers can use it."]
    agent.enforce(g, [])
    assert sum("must pass before" in u for u in g["unknowns"]) == 1 and sum(u.startswith("Whether the provider reviews") for u in g["unknowns"]) <= 1
    assert not any("customers" in u for u in g["unknowns"])


def test_no_review_needed_is_not_also_listed_as_an_open_question():
    claims = [{"id": "e1", "label": "official", "topic": "limit", "claim": "You can create and use a public connection without listing it.",
               "quote": "You can create and use a public connection without listing it.", "url": "https://developers.notion.com/x"},
              {"id": "e2", "label": "unknown", "topic": "review_wait", "claim": "We did not find a review time.", "quote": None, "url": None}]
    fin = dict(difficulty="Medium", rule="r", hands_on_min_minutes=15, hands_on_max_minutes=60, hands_on_basis="b", wait_min_days=None, wait_max_days=None,
               wait_text="None", wait_note=None, wait_source="no_review", evidence=["e1"])
    g = dict(test=dict(fin), launch=dict(fin), unknowns=[], steps=[], biggest_blocker="x", biggest_blocker_evidence=["e1"],
             customer_gate=dict(review_before_customers="no", what="Users can connect to an unlisted public connection without a review.",
                                unlisted_limits="", listing_review="", evidence=["e1", "e2"]))
    agent.no_review_facts(g)
    agent.enforce(g, claims)
    assert g["customer_gate"]["review_before_customers"] == "no" and g["customer_gate"]["evidence"] == ["e1"]
    assert agent.GAP not in g["unknowns"] and g["approval_trigger"]["text"].startswith("Nothing before your users connect")


def test_a_biggest_blocker_with_no_source_is_not_shown_as_one():
    g = {"steps": [], "unknowns": [], "prerequisites": [], "blockers": [], "approval_submit": [], "approval_rejections": [],
         "biggest_blocker": "No review requirement is specified.", "biggest_blocker_evidence": []}
    agent.sourced_only(g, {})
    assert g["biggest_blocker"] == "We could not establish the biggest blocker."


# Second fit-check review, 23 December
def test_the_top_says_who_does_what_and_shows_the_limit_before_approval():
    with TestClient(main.app) as c:
        gmail, github, slack, home = c.get("/g/gmail").text, c.get("/g/github").text, c.get("/g/slack").text, c.get("/").text
        md = c.get("/g/gmail.md").text
    top = gmail.split("Requirements before you start")[0]
    assert "What an agent can do for you, and where you take over" in top and "Only you:" in top and "capped at 100 new users" in top
    assert "SAML single sign-on" in github.split("Requirements before you start")[0]
    assert "This app is blocked" in gmail and "This app is blocked" not in github and "This app is blocked" not in slack
    assert "Your time and effort" in gmail and "Where to start" in gmail and "Still uncertain" in gmail and "No source to check" not in github
    assert "What an agent can do for you, and where you take over" in md and "Before approval:" in md
    assert "for your own OAuth app" in home and "Your hands-on work" in home and "/approach" in home


def test_a_stated_limit_is_shown_in_the_sources_words_even_when_the_gate_is_open():
    claims = [{"id": "e1", "label": "official", "topic": "limit", "url": "https://developers.zoom.us/docs/x",
               "claim": "We allow beta app access only to members of the developer's Zoom account.",
               "quote": "we allow beta app access only to members of the developer's Zoom account"}]
    fin = dict(difficulty="Medium", rule="r", hands_on_min_minutes=15, hands_on_max_minutes=30, hands_on_basis="b", wait_min_days=None, wait_max_days=None,
               wait_text="None", wait_note=None, wait_source="not_stated", evidence=[])
    g = dict(test=dict(fin), launch=dict(fin), unknowns=[], steps=[], biggest_blocker="x", biggest_blocker_evidence=["e1"],
             customer_gate=dict(review_before_customers="not_found", what="", unlisted_limits="", listing_review="", evidence=[]))
    agent.enforce(g, claims)
    assert g["customer_gate"]["review_before_customers"] == "not_found"
    assert g["customer_gate"]["unlisted_limits"] == "The source says: We allow beta app access only to members of the developer's Zoom account."
    assert g["customer_gate"]["limits_evidence"] == ["e1"] and [c["id"] for c in agent.cited(g, claims)] == ["e1"]
    claims[0].update(claim="The API is only available on paid plans during testing.", quote="only available on paid plans during testing")
    g["customer_gate"].update(unlisted_limits="", limits_evidence=[])
    agent.enforce(g, claims)
    assert g["customer_gate"]["unlisted_limits"] == ""                                   # "testing" alone is not "not yet approved"


def test_a_fact_that_repeats_its_quote_is_shown_once_and_a_stage_with_no_steps_gets_no_time():
    assert main.same_words("Go to the Zoom App Marketplace and create a General app.", "Go to the Zoom App Marketplace and create a General app")
    assert not main.same_words("GitHub shows the secret once.", "Make sure to copy it now")
    g = {"kind": "live", "guide": {"steps": [{"who": "you", "stage": "test"}, {"who": "you", "stage": "test"}]}}
    assert main.who_does(g)["all_yours"] and main.who_does(g)["rows"] == [("Only you", [1, 2])]


def test_turning_on_client_credentials_is_not_a_step_unless_composio_asks_for_it():
    step = lambda t, d: {"title": t, "detail": d, "who": "you", "stage": "test", "evidence": ["e1"], "link": None}
    mk = lambda: {"unknowns": [], "prerequisites": [], "blockers": [], "biggest_blocker": "x", "next_action": "n",
                  "steps": [step("Create the app", "Create a new OAuth application."), step("Toggle client credentials tokens", "Toggle on client credentials tokens for your OAuth2 app.")]}
    g = mk(); agent.fail_safe(g, {"e1": {"label": "official", "claim": "Create a new OAuth2 Application.", "quote": "", "topic": "step"}})
    assert [s["title"] for s in g["steps"]] == ["Create the app"]
    g = mk(); agent.fail_safe(g, {"e1": {"label": "composio", "claim": "Enable client credentials for this toolkit.", "quote": "", "topic": "step"}})
    assert len(g["steps"]) == 2
