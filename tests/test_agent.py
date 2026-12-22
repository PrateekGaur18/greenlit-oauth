"""The whole live path with fake Gemini, Tavily and web pages."""
import json
import pytest
from app import agent, check, db, llm

PAGE = "<p>Every new app is reviewed within ten business days of submission.</p><p>Create an OAuth app to get a client ID and a client secret.</p>" + "<p>Ordinary words to fill the page out.</p>" * 40
CLAIMS = [dict(topic="review_wait", claim="Review takes ten business days.", label="official", url="https://docs.example.com/a", quote="reviewed within ten business days"),
          dict(topic="cost", claim="It is free.", label="official", url="https://docs.example.com/a", quote="completely free of any charge"),
          dict(topic="step", claim="Every new app is reviewed.", label="official", url="https://docs.example.com/a", quote="Every new app is reviewed"),
          dict(topic="step", claim="Create an OAuth app to get a client ID.", label="official", url="https://docs.example.com/a", quote="Create an OAuth app to get a client ID"),
          dict(topic="blocker", claim="New apps wait for review.", label="official", url="https://docs.example.com/a", quote="new app is reviewed within ten business days"),
          dict(topic="contact", claim="No contact is published.", label="unknown", url=None, quote=None)]
FIN = dict(difficulty="Hard", rule="Review first.", hands_on_min_minutes=20, hands_on_max_minutes=40, hands_on_basis="Our estimate",
           wait_min_days=14, wait_max_days=14, wait_text="10 business days", wait_source="official", evidence=["e1", "nope"])
GATE = dict(review_before_customers="yes", what="Every new app is reviewed first.", unlisted_limits="", listing_review="", evidence=["e1"])
GUIDE = dict(headline="h", biggest_blocker="b", biggest_blocker_evidence=["e1"], own_app_advice="a", test=FIN, launch=FIN, customer_gate=GATE, prerequisites=[],
             steps=[dict(title="t", detail="d", stage="test", who="you", link="javascript:alert(1)", evidence=["e2"])],
             approval_trigger=dict(text="x", evidence=["e3", "e4", "e5"]), approval_submit=[], approval_rejections=[], blockers=[],
             message=dict(send_to="s", subject="s", body="b"), next_action="n", unknowns=[])
OK = dict(status="ok", name="Example", website="https://example.com", reason="r", source_url=None, alternatives=[])


def call(tool_name, **a):
    return dict(type="function_call", id=f"c{tool_name}", name=tool_name, arguments=a)


def said(o):
    return [dict(type="model_output", content=[dict(type="text", text=o if isinstance(o, str) else json.dumps(o))])]


@pytest.fixture
def go(monkeypatch):
    db.init()
    seen = []

    def start(rid, replies, query="example"):
        it = iter(replies)

        def fake(model, system, history, **kw):
            seen.append((model, list(history), kw))
            r = next(it)
            if isinstance(r, Exception):
                raise r
            return dict(steps=r, usage=dict(total_tokens=100))
        monkeypatch.setattr(llm, "gemini", fake)
        monkeypatch.setattr(llm, "search", lambda q: [dict(title="t", url="https://docs.example.com/a", snippet="s")])
        monkeypatch.setattr(llm, "extract", lambda u: "")
        monkeypatch.setattr(agent, "fetch", lambda u: PAGE)
        monkeypatch.setattr("app.check.fetch", lambda u: PAGE)
        db.x("DELETE FROM runs WHERE id=?", rid)
        db.x("INSERT INTO runs(id,query,who,status,started) VALUES(?,?,'x','running',0)", rid, query)
        agent.run_job(rid, query)
        r = db.q("SELECT * FROM runs WHERE id=?", rid)[0]
        return r, json.loads(r["result"]), seen
    return start


GOOD = [[call("web_search", query="example oauth"), call("read_page", url="https://docs.example.com/a")], [call("identify", **OK)],
        said("done"), said("done"), said("done"), said(dict(claims=CLAIMS)), said(dict(claims=CLAIMS)), said(GUIDE)]


def test_full_run(go):
    r, res, seen = go("full", GOOD)
    assert r["status"] == "done" and r["calls"] == 8 and r["tokens"] == 800
    g = json.loads(db.q("SELECT body FROM guides WHERE slug=?", res["slug"])[0]["body"])
    assert [c["check"] for c in g["claims"]] == ["found"] * 4 + ["not_applicable"]  # the claim with a made-up quote was refused
    assert any("not on that page" in json.dumps(h) for _, hist, _ in seen for h in hist)  # and the model was told why
    assert g["guide"]["launch"]["evidence"] == ["e1"]          # made-up evidence ids are dropped
    assert g["guide"]["steps"][0]["link"] is None              # only web links survive
    assert [h["type"] for h in seen[1][1]] == ["user_input", "function_call", "function_call", "function_result", "function_result"]
    kinds = {json.loads(e["body"])["kind"] for e in db.q("SELECT body FROM events WHERE run='full'")}
    assert kinds == {"phase", "search", "read", "found", "claim", "note"}


@pytest.mark.parametrize("status", ["ambiguous", "not_found", "no_oauth"])
def test_other_endings(go, status):
    r, res, _ = go(status, [[call("identify", **{**OK, "status": status})]] * 2)
    assert r["status"] == status and res["name"] == "Example"


def test_second_model_takes_over_at_the_start(go):
    r, _, seen = go("swap", [llm.Unavailable("limit")] + GOOD)
    assert r["status"] == "done" and seen[0][0] != seen[1][0] == seen[2][0]
    assert seen[-1][0] == agent.WRITERS[0]


def test_all_limits_reached(go):
    r, res, _ = go("limit", [llm.Unavailable("limit")] * len(agent.READERS))
    assert r["status"] == "failed" and "allowance" in res["message"]


def test_bad_draft_twice(go):
    r, res, _ = go("draft", GOOD[:-1] + [said("{}"), said("not json")])
    assert r["status"] == "failed" and "format check" in res["message"]


def test_private_page_is_refused():
    assert "Can't open" in agent.read(agent.Run("x"), "http://169.254.169.254/latest")


def test_schema_has_no_refs():
    assert "$ref" not in json.dumps(agent.flat(agent.Guide.model_json_schema())) and "$defs" not in json.dumps(agent.TOOLS)


def test_hidden_email_is_restored_not_guessed():
    key, addr = 0x2a, "dev@example.com"
    hexed = bytes([key, *(ord(ch) ^ key for ch in addr)]).hex()
    page = f'<p>Write to <a class="__cf_email__" data-cfemail="{hexed}">[email&#160;protected]</a> for help.</p>'
    assert addr in check.page_text(page)
    r = agent.Run("x"); r.pages["https://docs.example.com/c"] = "Contact us via [email protected] to ask for any assistance"
    c = dict(topic="contact", claim="Email help@example.com.", label="official", url="https://docs.example.com/c", quote="Contact us via [email protected] to ask for any assistance")
    assert "email address" in agent.vet(r, c, None)


def test_only_the_provider_is_official():
    ok = lambda u, n="Pipedrive", w="https://www.pipedrive.com": check.is_official(u, n, w)
    assert ok("https://pipedrive.readme.io/docs/x") and ok("https://developers.pipedrive.com/x")
    assert not ok("https://crmbooster.io/en/blog/pipedrive-marketplace") and not ok("https://pipedrive-experts.com/x")
    assert ok("https://learn.microsoft.com/en-us/linkedin/x", "LinkedIn", "linkedin.com")
    assert ok("https://developers.google.com/x", "Google Calendar", "https://calendar.google.com")
    assert ok("https://docs.acme.co.uk/x", "Acme Books", "https://www.acme.co.uk") and not ok("https://other.co.uk/x", "Acme Books", "https://www.acme.co.uk")


def test_quote_is_cut_to_the_part_on_the_page():
    page = "Private apps can be used in production and shared with selected users via a link."
    assert check.exact_part(page, "Private app: Private apps can be used in production and shared with selected users") == "Private apps can be used in production and shared with selected users"
    assert check.exact_part(page, "They never need any kind of approval from us") is None


def test_no_oauth_needs_the_providers_own_page(go):
    no = call("identify", **{**OK, "status": "no_oauth", "source_url": "https://blog.other.com/x"})
    r, res, seen = go("noauth", [[no], [call("read_page", url="https://docs.example.com/a")], [no]])
    assert r["status"] == "no_oauth" and res["source_url"] == "https://docs.example.com/a" and len(seen) == 3


def test_busy_models_are_tried_again_and_spent_ones_dropped(monkeypatch):
    from app import agent, llm
    asked = []

    def fake(m, *a, **k):
        asked.append(m)
        if m == "spent":
            raise llm.Unavailable("limit", "429 GenerateRequestsPerDayPerProject")
        if len(asked) < 4:
            raise llm.Unavailable("down", "503 busy")
        return {"usage": {"total_tokens": 5}}
    monkeypatch.setattr(llm, "gemini", fake)
    monkeypatch.setattr(agent, "WAITS", (0, 0, 0))
    monkeypatch.setattr(agent.db, "x", lambda *a: None)
    monkeypatch.setattr(agent.db, "event", lambda *a, **k: None)
    assert agent.Run("r").ask(["spent", "busy"], "", [])[1] == "busy"
    assert asked == ["spent", "busy", "busy", "busy"]


def test_no_review_facts_never_becomes_easy():
    from app import agent
    f = dict(difficulty="Easy", rule="", hands_on_min_minutes=0, hands_on_max_minutes=0, hands_on_basis="", wait_min_days=0,
             wait_max_days=0, wait_text="None", wait_note=None, wait_source="no_review", evidence=[])
    g = {"test": dict(f), "launch": dict(f), "steps": [], "unknowns": [], "approval_trigger": {"text": "No review", "evidence": []},
         "approval_submit": [{"text": "Nothing", "evidence": []}], "approval_rejections": []}
    out = agent.tidy(g, [{"id": "e1", "topic": "review_trigger", "label": "unknown", "claim": "We did not find one"}])
    assert out["launch"]["difficulty"] == "Medium" and out["launch"]["wait_source"] == "not_stated"
    assert out["launch"]["hands_on_max_minutes"] >= 15 and out["unknowns"] and out["test"]["difficulty"] == "Easy"


def test_a_wait_in_days_needs_a_quote_that_says_so():
    def run(text, quote):
        f = dict(wait_source="official", wait_text=text, wait_min_days=15, wait_max_days=30, evidence=["e1"])
        agent.sourced_wait(f, [{"id": "e1", "quote": quote}])
        return f["wait_source"], f["wait_max_days"]
    assert run("Reviews paused until January 5th, 2027", "Integration reviews are paused until January 5th, 2027") == ("official", None)
    assert run("About 2 weeks", "Smaller teams may face a legal review") == ("estimate", 30)
    assert run("About 30 days", "Reviews usually take 30 days") == ("official", 30)
