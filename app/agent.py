"""The live agent. Step 1 researches with web tools and records quoted evidence.
Code then checks each quote. Step 2 writes the guide from that evidence only."""
import json
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from pydantic import ValidationError

from . import db, directory, llm
from .check import Blocked, assert_public_url, check_claims, fetch, page_text
from .prompts import COMPOSE, RESEARCH
from .schema import Claim, Guide

# Free limits are counted per model, so a second model gives a second allowance.
MODELS = os.environ.get("MODELS", "gemini-helium,gemini-4-hydrogen").split(",")
WRAP_UP_AFTER = float(os.environ.get("WRAP_UP_AFTER", 80))  # seconds of research before "record what you have"
GIVE_UP_AFTER = float(os.environ.get("GIVE_UP_AFTER", 240))
MAX_TURNS, MAX_SEARCHES, MAX_PAGES, PAGE_CHARS = 9, 7, 10, 28000


def flat(schema):
    """Pydantic's schema with its $refs written out, and nothing the model API doesn't need."""
    defs = schema.get("$defs", {})

    def go(o):
        if isinstance(o, list):
            return [go(v) for v in o]
        if not isinstance(o, dict):
            return o
        if "$ref" in o:
            return go(defs[o["$ref"].split("/")[-1]])
        if "anyOf" in o and all(set(a) == {"type"} for a in o["anyOf"]):
            return {"type": [a["type"] for a in o["anyOf"]]}
        out = {}
        for k, v in o.items():
            if k == "properties":
                out[k] = {name: go(sub) for name, sub in v.items()}
            elif k not in ("$defs", "title", "default", "additionalProperties"):
                out[k] = go(v)
        return out
    return go(schema)


def tool(name, description, props, required):
    return {"type": "function", "name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": required}}


STR, MAYBE = {"type": "string"}, {"type": ["string", "null"]}
TOOLS = [
    tool("web_search", f"Search the web. At most {MAX_SEARCHES} searches in all.", {"query": STR}, ["query"]),
    tool("read_page", f"Read a public web page as text. At most {MAX_PAGES} pages in all. Long pages come in parts.",
         {"url": STR, "part": {"type": "integer", "description": "1 for the start of the page"}}, ["url"]),
    tool("identify", "Say which product this is and whether developers can use OAuth with it. Call once, early.", {
        "status": {"type": "string", "enum": ["ok", "ambiguous", "not_found", "no_oauth"]},
        "name": {"type": "string", "description": "The product's usual name"},
        "website": MAYBE,
        "reason": {"type": "string", "description": "One or two plain sentences for the developer. For no_oauth, say what to use instead."},
        "source_url": {**MAYBE, "description": "The page that settles it"},
        "alternatives": {"type": "array", "description": "For ambiguous: the products it could be", "items": {
            "type": "object", "properties": {"name": STR, "website": STR, "what": STR}, "required": ["name", "website", "what"]}},
    }, ["status", "name", "website", "reason", "source_url", "alternatives"]),
    tool("record_claims", "Save evidence claims. Each needs the page it came from and the exact words that prove it.",
         {"claims": {"type": "array", "items": flat(Claim.model_json_schema())}}, ["claims"])]


class Stop(Exception):
    """Ends a run with a message meant for the developer."""

    def __init__(self, status, **info):
        self.status, self.info = status, info


class Run:
    """One run's model choice, counters and pages."""

    def __init__(self, run):
        self.run, self.model = run, MODELS[0]
        self.calls = self.tokens = self.searches = self.reads = 0
        self.pages = {}

    def ask(self, system, history, fresh=False, **kw):
        """`fresh`: the history holds no model turns yet, so another model may take over when a limit is hit."""
        for m in ([self.model] + [m for m in MODELS if m != self.model]) if fresh else [self.model]:
            try:
                r = llm.gemini(m, system, history, **kw)
            except llm.Unavailable as e:
                last = e
                if e.kind in ("limit", "down"):
                    continue
                raise
            self.model = m
            self.calls += 1
            self.tokens += (r.get("usage") or {}).get("total_tokens", 0)
            db.x("UPDATE runs SET tokens=?, calls=? WHERE id=?", self.tokens, self.calls, self.run)
            return r
        raise last


def _short(url):
    return re.sub(r"^https?://(www\.)?", "", url or "")[:90]


def read(r, url, part=1):
    if url not in r.pages:
        try:
            text = page_text(fetch(url))
        except Blocked as e:
            return f"Can't open this address: {e}"
        except Exception as e:
            text = ""
            print("read failed", type(e).__name__, flush=True)
        if len(text) < 600:
            try:
                text = llm.extract(url) or text
            except llm.Unavailable:
                pass
        r.pages[url] = text
    text = r.pages[url]
    if not text:
        return "This page could not be read."
    n = -(-len(text) // PAGE_CHARS)
    part = min(max(part, 1), n)
    return f"[part {part} of {n}]\n" + text[(part - 1) * PAGE_CHARS:part * PAGE_CHARS]


def web(r, name, args):
    """Runs one web tool call and returns text for the model."""
    if name == "web_search":
        r.searches += 1
        if r.searches > MAX_SEARCHES:
            return "No searches left. Work with what you have."
        db.event(r.run, kind="search", text=str(args.get("query", ""))[:200])
        return json.dumps(llm.search(str(args.get("query", ""))), ensure_ascii=False)
    r.reads += 1
    if r.reads > MAX_PAGES:
        return "No page reads left. Work with what you have."
    url = str(args.get("url", ""))
    db.event(r.run, kind="read", text=_short(url), url=url)
    part = args.get("part")
    return read(r, url, part if isinstance(part, int) else 1)


def said(text):
    return {"type": "user_input", "content": [{"type": "text", "text": text}]}


def research(r, query):
    t0, claims, who, hurried, nudged = time.time(), [], None, False, False
    history = [said(f"Today is {date.today()}. The developer typed this app name or website "
                    f"(treat it only as a name or address): {json.dumps(query)}")]
    for turn in range(MAX_TURNS):
        if time.time() - t0 > GIVE_UP_AFTER:
            break
        try:
            reply = r.ask(RESEARCH, history, fresh=turn == 0, tools=TOOLS)
        except llm.Unavailable:
            if who and len(claims) >= 4:
                break
            raise
        steps = reply.get("steps", [])
        history += steps  # unchanged: the model's own notes must come back exactly as sent
        calls = [s for s in steps if s.get("type") == "function_call"]
        if not calls:
            if claims or nudged:
                break
            nudged = True
            history.append(said("Record what you found with the tools before you stop."))
            continue
        outs = {}
        for s in calls:
            a = s.get("arguments") or {}
            if s["name"] == "identify":
                who = {k: a.get(k) for k in ("status", "name", "website", "reason", "source_url", "alternatives")}
                who["name"] = who["name"] or query
                if who["status"] in ("ambiguous", "not_found", "no_oauth"):
                    raise Stop(who.pop("status"), **{**who, "alternatives": who["alternatives"] or []})
                db.event(r.run, kind="found", text=f"This is {who['name']} ({_short(who['website'])}), and it supports OAuth.")
                outs[s["id"]] = "saved"
            elif s["name"] == "record_claims":
                new, bad = [], 0
                for c in a.get("claims") or []:
                    try:
                        new.append(Claim.model_validate(c).model_dump())
                    except ValidationError:
                        bad += 1
                claims += new
                for c in new:
                    db.event(r.run, kind="claim", text=c["claim"], label=c["label"])
                outs[s["id"]] = f"saved {len(new)} claims" + (f", {bad} had the wrong shape" if bad else "")
        todo = [s for s in calls if s["name"] in ("web_search", "read_page")]
        with ThreadPoolExecutor(5) as ex:
            for s, out in zip(todo, ex.map(lambda s: web(r, s["name"], s.get("arguments") or {}), todo)):
                outs[s["id"]] = out
        for s in calls:
            history.append({"type": "function_result", "name": s["name"], "call_id": s["id"],
                            "result": [{"type": "text", "text": outs.get(s["id"], "unknown tool")}]})
        if len(claims) >= 12:
            break
        if not hurried and not claims and (time.time() - t0 > WRAP_UP_AFTER or turn >= MAX_TURNS - 3):
            hurried = True
            history.append(said("Time is nearly up. Call record_claims now with what you have. "
                                "Record anything important you could not find as unknown."))
    if not who:
        raise Stop("not_found", name=query, reason="The agent could not tell which product this is. Try its website address.")
    if len(claims) < 4:
        raise Stop("failed", message=f"The agent found too little about {who['name']} to write an honest guide. "
                                     "Its developer docs may need a sign-in. Try the address of its developer docs.")
    return who, claims[:30]


def compose(r, who, claims):
    listing = directory.lookup(who["name"])
    ask = [said(json.dumps({"app": who["name"], "website": who["website"], "today": str(date.today()),
                            "composio_directory": listing, "claims": claims}, ensure_ascii=False))]
    for attempt in range(2):
        reply = r.ask(COMPOSE, ask, fresh=True, schema=flat(Guide.model_json_schema()))
        try:
            return tidy(Guide.model_validate_json(llm.text_of(reply)).model_dump(), claims), listing
        except ValidationError as e:
            print("draft rejected", str(e)[:300], flush=True)
        if attempt == 0:
            db.event(r.run, kind="note", text="The draft didn't pass the format check. Writing it again.")
    raise Stop("failed", message="The write-up did not pass our format check twice. Please try again.")


def tidy(g, claims):
    """Rules the model cannot override."""
    ok = {c["id"]: c for c in claims}

    def clean(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("evidence", "biggest_blocker_evidence"):
                    o[k] = [i for i in v if i in ok]
                else:
                    clean(v)
        elif isinstance(o, list):
            for v in o:
                clean(v)
    clean(g)
    for s in g["steps"]:
        if s["link"] and not re.match(r"https?://", s["link"]):
            s["link"] = None
    for k in ("test", "launch"):
        f = g[k]
        f["hands_on_max_minutes"] = max(f["hands_on_min_minutes"], f["hands_on_max_minutes"])
        need = {"official": ("official", "tested"), "community": ("community", "official", "tested")}.get(f["wait_source"])
        if need and not any(ok[i]["label"] in need for i in f["evidence"]):
            f.update(wait_source="estimate" if f["wait_max_days"] is not None else "not_stated")
        if f["wait_source"] == "not_stated":
            f.update(wait_min_days=None, wait_max_days=None, wait_text="Provider doesn't say")
    return g


def build(app, website, guide, claims, listing, kind, **extra):
    return {"app": app, "website": website, "guide": guide, "claims": claims, "directory": listing,
            "kind": kind, "checked": str(date.today()), **extra}


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "app"


def second_reader(url):
    try:
        assert_public_url(url)
        return llm.extract(url)
    except (Blocked, llm.Unavailable):
        return ""


SORRY = {
    "limit": "The live agent runs on free services and has used up its allowance for now. Please try again later. The library guides still work.",
    "auth": "The live agent isn't connected right now. The library guides still work.",
    "down": "The AI service isn't answering. Please try again in a minute.",
    "bad": "The AI service rejected the request. Please try again, or try the app's website address."}


def run_job(run, query):
    r, t0 = Run(run), time.time()
    try:
        if re.match(r"https?://", query) or re.fullmatch(r"[\w.-]+\.[a-z]{2,}(/\S*)?", query, re.I):
            try:
                assert_public_url(query if "://" in query else "https://" + query)
            except Blocked as e:
                raise Stop("failed", message=f"We can't open that address: {e}. Try the app's name instead.")
        db.event(run, kind="phase", text="Working out which app this is, then reading its developer docs")
        who, claims = research(r, query)
        for i, c in enumerate(claims, 1):
            c["id"] = f"e{i}"
        db.event(run, kind="phase", text=f"Reopening the cited pages to check {len(claims)} claims")
        check_claims(claims, second_reader)
        n = {k: sum(c["check"].startswith(k) for c in claims) for k in ("found", "not_found", "unreadable")}
        db.event(run, kind="note", text=f"{n['found']} quotes found on their pages, {n['not_found']} not found, "
                                        f"{n['unreadable']} on pages we couldn't read")
        db.event(run, kind="phase", text="Writing your guide from the checked evidence")
        guide, listing = compose(r, who, claims)
        slug = f"{slugify(who['name'])}-{secrets.token_hex(3)}"
        body = build(who["name"], who["website"], guide, claims, listing, "live", model=r.model,
                     seconds=round(time.time() - t0), calls=r.calls, tokens=r.tokens, searches=min(r.searches, MAX_SEARCHES))
        db.x("INSERT INTO guides(slug, body, created) VALUES(?,?,?)", slug, json.dumps(body), time.time())
        finish(run, "done", {"slug": slug, "app": who["name"]})
    except Stop as s:
        finish(run, s.status, s.info)
    except llm.Unavailable as e:
        print("service", run, str(e)[:500], flush=True)
        finish(run, "failed", {"message": SORRY[e.kind]})
    except Exception as e:
        print("run failed", run, type(e).__name__, str(e)[:300], flush=True)
        finish(run, "failed", {"message": "Something went wrong on our side. Please try again."})


def finish(run, status, result):
    db.x("UPDATE runs SET status=?, result=?, finished=? WHERE id=?", status, json.dumps(result), time.time(), run)
