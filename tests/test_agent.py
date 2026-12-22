"""The whole live path with fake Gemini, Tavily and web pages."""
import json
import pytest
from app import agent, db, llm

PAGE = "<p>Every new app is reviewed within ten business days of submission.</p>" + "<p>Ordinary words to fill the page out.</p>" * 40
CLAIMS = [dict(topic="review_wait", claim="Review takes ten business days.", label="official", url="https://docs.example.com/a", quote="reviewed within ten business days"),
          dict(topic="cost", claim="It is free.", label="official", url="https://docs.example.com/a", quote="completely free of any charge"),
          dict(topic="step", claim="Every new app is reviewed.", label="official", url="https://docs.example.com/a", quote="Every new app is reviewed"),
          dict(topic="contact", claim="No contact is published.", label="unknown", url=None, quote=None)]
FIN = dict(difficulty="Hard", rule="Review first.", hands_on_min_minutes=20, hands_on_max_minutes=40, hands_on_basis="Our estimate",
           wait_min_days=14, wait_max_days=14, wait_text="10 business days", wait_source="official", evidence=["e1", "nope"])
GUIDE = dict(headline="h", biggest_blocker="b", biggest_blocker_evidence=["e1"], own_app_advice="a", test=FIN, launch=FIN, prerequisites=[],
             steps=[dict(title="t", detail="d", stage="test", who="you", link="javascript:alert(1)", evidence=[])],
             approval_trigger=dict(text="x", evidence=[]), approval_submit=[], approval_rejections=[], blockers=[],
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
        [call("record_claims", claims=CLAIMS)], said("done"), said(GUIDE)]


def test_full_run(go):
    r, res, seen = go("full", GOOD)
    assert r["status"] == "done" and r["calls"] == 5 and r["tokens"] == 500
    g = json.loads(db.q("SELECT body FROM guides WHERE slug=?", res["slug"])[0]["body"])
    assert [c["check"] for c in g["claims"]] == ["found", "not_found", "found", "not_applicable"]
    assert g["claims"][1]["label"] == "unconfirmed"            # a quote that isn't on the page loses its source label
    assert g["guide"]["launch"]["evidence"] == ["e1"]          # made-up evidence ids are dropped
    assert g["guide"]["steps"][0]["link"] is None              # only web links survive
    assert [h["type"] for h in seen[1][1]] == ["user_input", "function_call", "function_call", "function_result", "function_result"]
    kinds = {json.loads(e["body"])["kind"] for e in db.q("SELECT body FROM events WHERE run='full'")}
    assert kinds == {"phase", "search", "read", "found", "claim", "note"}


@pytest.mark.parametrize("status", ["ambiguous", "not_found", "no_oauth"])
def test_other_endings(go, status):
    r, res, _ = go(status, [[call("identify", **{**OK, "status": status})]])
    assert r["status"] == status and res["name"] == "Example"


def test_second_model_takes_over_at_the_start(go):
    r, _, seen = go("swap", [llm.Unavailable("limit")] + GOOD)
    assert r["status"] == "done" and seen[0][0] != seen[1][0] == seen[2][0]


def test_all_limits_reached(go):
    r, res, _ = go("limit", [llm.Unavailable("limit")] * 2)
    assert r["status"] == "failed" and "allowance" in res["message"]


def test_bad_draft_twice(go):
    r, res, _ = go("draft", GOOD[:4] + [said("{}"), said("not json")])
    assert r["status"] == "failed" and "format check" in res["message"]


def test_private_page_is_refused():
    assert "Can't open" in agent.read(agent.Run("x"), "http://169.254.169.254/latest")


def test_schema_has_no_refs():
    assert "$ref" not in json.dumps(agent.flat(agent.Guide.model_json_schema())) and "$defs" not in json.dumps(agent.TOOLS)
