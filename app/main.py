import asyncio
import hashlib
import json
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as NotThere
from markdown_it import MarkdownIt

from . import agent, db, directory

ROOT = Path(__file__).parent
LIB = ROOT.parent / "library"
PER_PERSON_HOURLY = int(os.environ.get("RUNS_PER_HOUR", 6))
RUNS_PER_DAY = int(os.environ.get("RUNS_PER_DAY", 25))
MAX_AT_ONCE = int(os.environ.get("MAX_AT_ONCE", 2))
SALT = secrets.token_hex(8)
start_lock = threading.Lock()


@asynccontextmanager
async def lifespan(_):
    db.init()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
T = Jinja2Templates(directory=ROOT / "templates")

class Head:
    """Answers HEAD like GET without the body, so link checkers and previews don't see an error."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "HEAD" or scope["path"].endswith("/events"):
            return await self.inner(scope, receive, send)

        async def bare(m):
            await send({**m, "body": b""} if m["type"] == "http.response.body" else m)
        await self.inner({**scope, "method": "GET"}, receive, bare)


app.add_middleware(Head)


@app.exception_handler(NotThere)
async def not_there(request: Request, e: NotThere):
    if e.status_code != 404:
        return JSONResponse({"error": e.detail}, e.status_code, headers=e.headers)
    return page(request, "message.html", 404, title="We don't have that page", text="The link may be mistyped. Look up an app instead.")


LABELS = {"tested": "Tested", "official": "Official source", "community": "Community report",
          "estimate": "Our estimate", "unknown": "Unknown", "unconfirmed": "Unconfirmed"}
WHO = {"agent": "Agent can do", "prepare": "Agent prepares, you check and submit", "you": "Only you"}
WAIT = {"official": "Official source", "community": "Community report", "estimate": "Our estimate",
        "not_stated": "Unknown", "no_review": "No review step in the sources we read"}
VS = "https://docs.composio.dev/docs/authentication/custom-app-vs-managed-app"  # read 2026-12-22
VERSION = str(int(max(p.stat().st_mtime for p in (Path(__file__).parent / "static").iterdir())))


def library():
    out = [{"slug": p.stem, **json.loads(p.read_text())} for p in LIB.glob("*.json")]
    return sorted(out, key=lambda g: g.get("order", 99))


def get_guide(slug):
    if not re.fullmatch(r"[a-z0-9-]{1,60}", slug):
        return None
    p = LIB / f"{slug}.json"
    if p.exists():
        return {"slug": slug, **json.loads(p.read_text())}
    r = db.q("SELECT body FROM guides WHERE slug=?", slug)
    if not r:
        return None
    g = json.loads(r[0]["body"])
    for k in ("test", "launch"):  # guides saved before this rule existed
        agent.sourced_wait(g["guide"][k], g["claims"])
    return {"slug": slug, **g}


def mins(a, b):
    def f(m):
        return f"{m} min" if m < 90 else f"{m / 60:.1f}".rstrip("0").rstrip(".") + " hours"
    if a == b:
        return f(a)
    if b < 90:
        return f"{a}–{b} min"
    if a < 90 and a % 60:
        return f"{f(a)} to {f(b)}"
    if a < 90:
        return f"{a // 60}–{f(b)}"
    return f(a).replace(" hours", "") + "–" + f(b)


STAGE = {"test": ("Stage 1: Try it yourself", "Only you use it. You connect one account of your own, or a test account, to check that your agent works."),
         "launch": ("Stage 2: Let your customers use it", "People outside your team connect their own accounts through your app.")}


def wait_words(f, app):
    return "No published time" if f["wait_source"] == "not_stated" else f["wait_text"]


def wait_why(f, app):
    """One line on where the wait comes from. A missing time is said once, not three times."""
    note = f.get("wait_note")
    if f["wait_source"] == "not_stated":
        return note or f"{app} doesn't say how long approval takes. Ask before you promise a date."
    return f"{WAIT[f['wait_source']]}." + (f" {note}" if note else "")


T.env.globals.update(VS=VS, V=VERSION, LABELS=LABELS, WHO=WHO, STAGE=STAGE, mins=mins, wait_words=wait_words, wait_why=wait_why)
T.env.filters["host"] = lambda u: re.sub(r"^https?://(www\.)?", "", u or "").split("/")[0]
T.env.filters["web"] = lambda u: u if u and re.match(r"https?://", u) else None


DASHBOARD, QUICKSTART = "https://dashboard.composio.dev", "https://docs.composio.dev/docs/quickstart"  # both opened 2026-12-22
T.env.globals.update(DASHBOARD=DASHBOARD, QUICKSTART=QUICKSTART)


def typed_key(q):
    """What someone typed, ready to match: "https://www.slack.com/x", "slack.com" and "Slack" find the same guide."""
    host = re.fullmatch(r"(?:https?://)?(?:www\.)?([\w-]+(?:\.[\w-]+)+)(?:[/?#]\S*)?", q.strip(), re.I)
    return directory.norm(host[1] if host else q)


def page(req, name, status=200, **ctx):
    return T.TemplateResponse(req, name, ctx, status_code=status)


def toolkit(g):
    return g["directory"]["url"].rsplit("/", 1)[-1]


T.env.globals["toolkit"] = toolkit


def md(g):
    ids, G = {c["id"]: c for c in g["claims"]}, g["guide"]

    def ev(l):
        return " " + "".join(f"[{i}]" for i in l) if l else " (our estimate)"
    o = [f"# {g['app']}: setting up your own OAuth app", "", G["headline"], "",
         f"Checked {g['checked']}. " + ("Library guide." if g["kind"] == "library" else "Agent-generated, not reviewed by a person." + (" Written by a lighter model because the stronger ones were busy." if g.get("light") else "")), "",
         "## What it takes, in two stages", "", "| | Difficulty | Your time | Time you wait for approval |", "|---|---|---|---|"]
    for k, (n, who) in STAGE.items():
        f = G[k]
        o.append(f"| **{n}.** {who} | {f['difficulty']} | {mins(f['hands_on_min_minutes'], f['hands_on_max_minutes'])} | {wait_words(f, g['app'])}. {wait_why(f, g['app'])} |")
    o += ["", f"Biggest likely blocker: {G['biggest_blocker']}{ev(G['biggest_blocker_evidence'])}", "",
          "## Do you need your own app?", "", G["own_app_advice"], ""]
    if g["directory"]["status"] == "managed":
        o += ["Fastest route, with Composio's managed app: run the quickstart (" + QUICKSTART + "), ask your agent for one real task in this app, open the Connect Link it gives you and approve with a test account. Then check the permissions cover what you need. Our estimate: 15 to 30 minutes. No app to register and no review of your own. Composio says managed apps work in production, but provider rate limits are shared with its other customers, and users reconnect once if you move to your own app later. " + VS, ""]
    o += ["**The times and steps on this page are for setting up your own app.**", "", "## Before you start", ""]
    o += [f"- {p['item']}: {p['why']} (for stage {1 if p['needed_for'] == 'test' else 2}){ev(p['evidence'])}" for p in G["prerequisites"]]
    if g.get("attempt"):
        o += ["", "## What we tried ourselves", "", g["attempt"]]
    o += ["", "## Steps", ""]
    if g["directory"]["status"] != "not_listed":
        o += ["**The Composio side, for your own app** (our estimate: 10 minutes, within the times above)", "",
              f"- In the Composio dashboard ({DASHBOARD}), open Auth Configs, click Create Auth Config, choose {g['directory']['name']} and use your own credentials.",
              "- Copy the redirect URL it shows into your provider app. Paste the provider's client ID and secret back into Composio, then create the auth config.",
              f"- Copy the auth config ID (like ac_1234abcd) and pass it whenever you create a session: `auth_configs={{\"{toolkit(g)}\": \"ac_...\"}}`. **Without the ID, you are testing Composio's app, not yours,** where it has one. {VS} To be sure, check that the sign-in screen shows your app's name.", ""]
    o += [f"{n}. **{s['title']}** [{WHO[s['who']]}; stage {1 if s['stage'] == 'test' else 2}] {s['detail']}{' ' + s['link'] if s['link'] else ''}{ev(s['evidence'])}" for n, s in enumerate(G["steps"], 1)]
    o += ["", "## Approval", "", G["approval_trigger"]["text"] + ev(G["approval_trigger"]["evidence"]), "", "What to submit:", ""]
    o += [f"- {i['text']}{ev(i['evidence'])}" for i in G["approval_submit"]] or ["- Nothing found"]
    o += ["", "Common reasons for rejection:", ""]
    o += [f"- {i['text']}{ev(i['evidence'])}" for i in G["approval_rejections"]] or ["- None published that we found"]
    o += ["", "## If you get stuck", ""]
    o += [f"- If you see: {b['see']} Do: {b['do']}{' Contact: ' + b['contact'] if b['contact'] else ''}{ev(b['evidence'])}" for b in G["blockers"]]
    o += ["", f"Message to send ({G['message']['send_to']}). Subject: {G['message']['subject']}", "", "```", G["message"]["body"], "```", "",
          "## Do this next", "", G["next_action"], "", "## What we could not establish", ""]
    o += [f"- {u}" for u in G["unknowns"]] + ["", "## Evidence", ""]
    o += [f"- [{i}] {LABELS[c['label']]}: {c['claim']}" + (f' "{c["quote"]}"' if c.get("quote") else "") + (f" {c['url']}" if c.get("url") else "") + (f" ({c['note']})" if c["label"] == "tested" and c.get("note") else "") for i, c in ids.items()]
    return "\n".join(o) + "\n"


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    newest = {}
    for r in db.q("SELECT result FROM runs WHERE status='done' ORDER BY finished DESC LIMIT 40"):
        g = json.loads(r["result"])
        newest.setdefault(g["app"], g)
    recent = list(newest.values())[:6]
    return page(request, "home.html", guides=library(), recent=recent)


def person(request):
    ip = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", "").split(",")[-1].strip() or request.client.host
    return hashlib.sha256((SALT + ip).encode()).hexdigest()[:16]


@app.post("/new")
def new(request: Request, q: str = Form(""), again: str = Form("")):
    q = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f]", " ", q)).strip()
    if not 2 <= len(q) <= 120:
        return page(request, "message.html", 400, title="Type an app name or website", text="Use 2 to 120 characters, for example Granola or granola.ai.")
    if not again:
        key = typed_key(q)
        for g in library():
            if key in {directory.norm(g["app"]), g["slug"], directory.norm(re.sub(r"^https?://(www\.)?|/.*$", "", g["website"] or ""))} | set(g.get("aliases", [])):
                return RedirectResponse(f"/g/{g['slug']}", 303)
        for r in db.q("SELECT result FROM runs WHERE status='done' AND lower(query)=? AND finished>? ORDER BY finished DESC LIMIT 1", q.lower(), time.time() - 14 * 86400):
            return page(request, "exists.html", q=q, **json.loads(r["result"]))
    who, now = person(request), time.time()
    with start_lock:
        if db.q("SELECT count(*) n FROM runs WHERE who=? AND started>?", who, now - 3600)[0]["n"] >= PER_PERSON_HOURLY:
            return page(request, "message.html", 429, title="You've reached the hourly limit", text=f"Each person can start {PER_PERSON_HOURLY} live guides an hour, so the free allowance is shared fairly. The library guides are always open.")
        busy = db.q("SELECT count(*) n FROM runs WHERE status='running'")[0]["n"]
        if db.q("SELECT count(*) n FROM runs WHERE started>?", now - 86400)[0]["n"] >= RUNS_PER_DAY:
            return page(request, "message.html", 429, title="Today's live guides are used up", text="The agent runs on free services with a daily allowance. Please try again tomorrow, or use the library guides.")
        if busy >= MAX_AT_ONCE:
            return page(request, "message.html", 429, title="The agent is busy", text="Two guides are being written right now. Please try again in about three minutes.")
        run = secrets.token_hex(6)
        db.x("INSERT INTO runs(id, query, who, status, started) VALUES(?,?,?,?,?)", run, q, who, "running", now)
    db.event(run, kind="phase", text=f"Started on “{q}”")
    threading.Thread(target=agent.run_job, args=(run, q), daemon=True).start()
    return RedirectResponse(f"/run/{run}", 303)


@app.get("/run/{run}", response_class=HTMLResponse)
def show_run(request: Request, run: str):
    r = db.q("SELECT id, query, status, result, started, finished FROM runs WHERE id=?", run)
    if not r:
        return page(request, "message.html", 404, title="We don't have that run", text="The link may be mistyped. Start a new guide from the home page.")
    r = r[0]
    result = json.loads(r["result"] or "{}")
    if r["status"] == "done":
        return RedirectResponse(f"/g/{result['slug']}", 303)
    return page(request, "run.html", r=r, result=result, now=time.time())


@app.get("/run/{run}/events")
async def events(request: Request, run: str):
    last = request.headers.get("last-event-id", "0")
    last = int(last) if last.isdigit() else 0

    async def go():
        n, beat = last, time.time()
        while not await request.is_disconnected():
            st = db.q("SELECT status, result FROM runs WHERE id=?", run)  # read before events, so none are missed at the end
            for e in db.q("SELECT n, body FROM events WHERE run=? AND n>? ORDER BY n", run, n):
                n = e["n"]
                yield f"id: {n}\ndata: {e['body']}\n\n"
            if not st or st[0]["status"] != "running":
                yield f"event: end\ndata: {json.dumps({'status': st[0]['status'] if st else 'failed', **json.loads((st[0]['result'] if st else None) or '{}')})}\n\n"
                return
            if time.time() - beat > 10:
                beat = time.time()
                yield ": still working\n\n"
            await asyncio.sleep(0.4)
    return StreamingResponse(go(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"})


@app.get("/g/{slug}.md", response_class=PlainTextResponse)
def guide_md(slug: str):
    g = get_guide(slug)
    return PlainTextResponse(md(g), media_type="text/markdown; charset=utf-8") if g else PlainTextResponse("Not found", 404)


@app.get("/g/{slug}.json")
def guide_json(slug: str):
    g = get_guide(slug)
    return JSONResponse(g) if g else JSONResponse({"error": "not found"}, 404)


@app.get("/g/{slug}", response_class=HTMLResponse)
def guide(request: Request, slug: str):
    g = get_guide(slug)
    if not g:
        return page(request, "message.html", 404, title="We don't have that guide", text="The link may be mistyped. Search for the app from the home page.")
    order = {c["id"]: n for n, c in enumerate(g["claims"], 1)}
    return page(request, "guide.html", g=g, G=g["guide"], C={c["id"]: c for c in g["claims"]}, order=order)


def doc_page(request, name, title):
    p = ROOT.parent / "docs" / name
    body = MarkdownIt("commonmark", {"html": False}).enable("table").render(p.read_text()) if p.exists() else ""
    return page(request, "doc.html", title=title, body=body)


@app.get("/checks", response_class=HTMLResponse)
def checks(request: Request):
    return doc_page(request, "checks.md", "What we checked")


@app.get("/approach", response_class=HTMLResponse)
def approach(request: Request):
    return doc_page(request, "approach.md", "Why it works this way")


@app.get("/llms.txt", response_class=PlainTextResponse)
def llms(request: Request):
    b = str(request.base_url)
    if request.headers.get("x-forwarded-proto") == "https":  # Railway ends the secure connection before us
        b = b.replace("http://", "https://", 1)
    return "# Greenlit\n\n> How to set up your own OAuth app with a provider and get it approved.\n\n" + "".join(f"- [{g['app']}]({b}g/{g['slug']}.md): {g['guide']['headline']}\n" for g in library())


@app.get("/healthz")
def healthz():
    return {"ok": True, "guides": len(library()), "runs": db.q("SELECT count(*) n FROM runs")[0]["n"]}
