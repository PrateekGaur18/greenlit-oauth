import copy

import pytest
from fastapi.testclient import TestClient
from app import agent, check, directory, main

@pytest.mark.parametrize("u", ["http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest", "http://10.0.0.1/", "http://[::1]/", "http://[::ffff:10.0.0.1]/", "file:///etc/passwd", "http://user@example.com/", "http://example.com:8080/"])
def test_private_addresses_blocked(u):
    with pytest.raises(check.Blocked):
        check.assert_public_url(u)

def test_quote_check():
    page = "<p>Review takes <b>up to 10</b> business&nbsp;days.</p>" + "<p>filler text here</p>" * 60
    assert check.quote_status(page, "up to 10 business days") == "found"
    assert check.quote_status(page, "up to 30 business days") == "not_found"
    assert check.quote_status("<div id=root></div>", "up to 10 business days") == "unreadable"

def test_directory():
    assert directory.lookup("Gmail")["status"] == "managed"
    assert directory.lookup("Definitely Not An App")["status"] == "not_listed"

FIN = dict(difficulty="Hard", rule="r", hands_on_min_minutes=30, hands_on_max_minutes=20, hands_on_basis="b", wait_min_days=5, wait_max_days=10, wait_text="10 days", wait_source="official", evidence=["e2", "zz"])

def test_wait_needs_a_matching_source():
    gate = dict(review_before_customers="yes", what="Apps are reviewed.", unlisted_limits="", listing_review="", evidence=["e3"])
    g = dict(test=copy.deepcopy(FIN), launch=copy.deepcopy(FIN), steps=[], customer_gate=gate)
    out = agent.tidy(g, [dict(id="e2", label="unconfirmed", topic="review_wait"),
                         dict(id="e3", label="official", topic="review_trigger", claim="Every app is reviewed before users can connect.", quote="q")])
    assert out["launch"]["wait_source"] == "estimate" and out["launch"]["evidence"] == ["e2"]
    assert out["launch"]["hands_on_max_minutes"] == 30

def test_pages_and_limits(monkeypatch):
    monkeypatch.setattr(agent, "run_job", lambda run, q, anyway=False: None)
    with TestClient(main.app) as c:
        assert c.get("/").status_code == 200
        assert c.get("/g/nope").status_code == 404
        assert c.post("/new", data={"q": "x"}).status_code == 400
        for g in main.library():
            for ext in ("", ".md", ".json"):
                assert c.get(f"/g/{g['slug']}{ext}").status_code == 200
        codes = [c.post("/new", data={"q": f"app {i}"}, follow_redirects=False).status_code for i in range(3)]
        assert codes == [303, 303, 429]

def test_no_key_gives_a_clear_message(monkeypatch):
    import json
    from app import db
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db.init()
    db.x("INSERT INTO runs(id,query,who,status,started) VALUES('t1','granola','x','running',0)")
    agent.run_job("t1", "granola")
    r = db.q("SELECT status, result FROM runs WHERE id='t1'")[0]
    assert r["status"] == "failed" and "library guides" in json.loads(r["result"])["message"]
