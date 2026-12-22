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

from . import agent, db, directory, library as lib

ROOT = Path(__file__).parent
LIB = ROOT.parent / "library"
PER_PERSON_HOURLY = int(os.environ.get("RUNS_PER_HOUR", 6))
RUNS_PER_DAY = int(os.environ.get("RUNS_PER_DAY", 25))
MAX_AT_ONCE = int(os.environ.get("MAX_AT_ONCE", 2))
SHOW_RECENT = os.environ.get("SHOW_RECENT") == "1"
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
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self' data:; script-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def safe_headers(request: Request, call_next):
    r = await call_next(request)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin",
                      "Content-Security-Policy": CSP})
    if request.headers.get("x-forwarded-proto") == "https":
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    return r


@app.exception_handler(NotThere)
async def not_there(request: Request, e: NotThere):
    if e.status_code != 404:
        return JSONResponse({"error": e.detail}, e.status_code, headers=e.headers)
    return page(request, "message.html", 404, title="We don't have that page", text="The link may be mistyped. Look up an app instead.")


LABELS = {"tested": "Tested", "official": "Official source", "community": "Community report", "composio": "Composio's own page",
          "estimate": "Our estimate", "unknown": "Unknown", "unconfirmed": "Unconfirmed"}
WHO = {"agent": "An AI agent can do it", "prepare": "An AI agent prepares, you check and submit", "you": "Only you"}
WAIT = {"official": "Official source", "community": "Community report", "estimate": "Our estimate",
        "not_stated": "Unknown", "no_review": "No review step in the sources we read"}
VS = "https://docs.composio.dev/docs/authentication/custom-app-vs-managed-app"  # these four read 2026-12-22
LIMITS, SCOPES, BRAND = ("https://docs.composio.dev/reference/rate-limits", "https://docs.composio.dev/docs/authentication/controlling-scopes",
                         "https://docs.composio.dev/docs/authentication/white-labeling-authentication")
VERSION = str(int(max(p.stat().st_mtime for p in (Path(__file__).parent / "static").iterdir())))


library = lib.guides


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
    if g.get("rules") != agent.RULES:  # written under older rules: hold it to today's, and say so on the page
        for k in ("test", "launch"):
            agent.sourced_wait(g["guide"][k], g["claims"])
        agent.live_rules(g["guide"])
        agent.enforce(g["guide"], g["claims"])
        g["claims"] = agent.cited(g["guide"], g["claims"])
        g["directory"] = directory.lookup(g["app"])
        g["old"] = True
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


STAGE = {"test": ("Stage 1: Try it yourself", "Only you use it. You connect a test account, or your own account where the provider allows it, to check that your agent works."),
         "launch": ("Stage 2: Let your users connect", "People outside your team connect their own accounts through your app.")}


def managed_cases(g):
    """The four cases, with Google's own error message only on a Google app's guide."""
    google = "google" in (g.get("website") or "").lower() or g.get("slug") == "gmail"
    return [(a, b.replace("{GOOGLE}", ' (Google shows "This app is blocked")' if google else ""), u) for a, b, u in MANAGED]


def who_does(g):
    """Which steps an AI agent can do for the developer, and which only the developer can. Step numbers as shown on the page."""
    steps = g["guide"]["steps"]
    rows = [(WHO[k], [n for n, s in enumerate(steps, 1) if s["who"] == k]) for k in ("agent", "prepare", "you")]
    return {"rows": [(a, b) for a, b in rows if b], "all_yours": g["kind"] != "library" and bool(steps) and all(s["who"] == "you" for s in steps)}


def same_words(a, b):
    """A fact that only repeats its quote is shown once."""
    flat = lambda s: re.sub(r"\W+", " ", s or "").strip().lower()
    return flat(a) == flat(b)


def wait_words(f, app):
    return "No published time" if f["wait_source"] == "not_stated" else f["wait_text"]


def wait_why(f, app):
    """One line on where the wait comes from. A missing time is said once, not three times."""
    note = f.get("wait_note")
    if f["wait_source"] == "not_stated":
        return note or f"{app} doesn't say how long approval takes. Ask before you promise a date."
    return f"{WAIT[f['wait_source']]}." + (f" {note}" if note else "")


T.env.globals.update(managed_cases=managed_cases, who_does=who_does, same_words=same_words, LIMITS=LIMITS, SCOPES=SCOPES, BRAND=BRAND, VS=VS, V=VERSION, LABELS=LABELS, WHO=WHO, STAGE=STAGE, mins=mins, wait_words=wait_words, wait_why=wait_why)
T.env.filters["host"] = lambda u: re.sub(r"^https?://(www\.)?", "", u or "").split("/")[0]
T.env.filters["web"] = lambda u: u if u and re.match(r"https?://", u) else None


DASHBOARD, QUICKSTART = "https://dashboard.composio.dev", "https://docs.composio.dev/docs/quickstart"  # both opened 2026-12-22
T.env.globals.update(DASHBOARD=DASHBOARD, QUICKSTART=QUICKSTART)


typed_key = lib.typed_key
REDIRECTS = ["https://backend.composio.dev/api/v1/auth-apps/add", "https://backend.composio.dev/api/v3/toolkits/auth/callback"]  # Composio's docs, read 2026-12-22
T.env.globals.update(REDIRECTS=REDIRECTS, RULES=agent.RULES)


def own_app(g):
    """The answer to "do you need your own app?", from Composio's list. The page and the plain-text version say the same."""
    d = g["directory"]
    close = f" This is the closest name in Composio's list to {g['app']}, so check it is the same product." if d.get("match") == "close" else ""
    if d["status"] == "managed":
        return f"Not necessarily. Composio already provides an OAuth app for {d['name']}.{close}"
    if d["status"] == "bring_your_own":
        return f"Yes, with Composio you do. Its directory lists {d['name']} as \"bring your own OAuth app\".{close}"
    return "We could not match this name in Composio's directory, so we can't say. Search for the app there before you register anything."


def theirs(g, s):
    """Says so when a step rests only on Composio's page, which can lag behind the provider's own menus."""
    labels = {c["label"] for c in g["claims"] if c["id"] in s["evidence"]}
    return " (From Composio's page. If the menu has moved, search the provider's docs for the name.)" if labels == {"composio"} else ""


def composio_says(g):
    """What Composio's own page for this app says. It can differ from Composio's general advice, so the page shows both."""
    says = [c for c in g["claims"] if (c.get("url") or "").startswith("https://docs.composio.dev/toolkits/") and c["label"] not in ("unknown", "unconfirmed")]
    # A library guide cites Composio's setup notes in its steps, so the top of the page keeps only what bears on this question.
    return [c for c in says if c.get("topic") in ("need_own_app", "limit")] if g["kind"] == "library" else says


# When Composio's managed app stops being enough. Each line is from the Composio page linked beside it, read 2026-12-22.
MANAGED = [
    ("It is shared, and Composio rate-limits it.", "Composio limits calls to its managed apps for each organisation (its docs call these managed app rate limits). A refused call returns HTTP 429 with error code 7800. "
     "Limits are set per toolkit, some toolkits have none, and they are higher on higher plans. Your own app is not subject to them, though the provider's own limits still apply.", LIMITS),
    ("Move early if you expect volume.", "Composio recommends your own app for higher volume, and setting it up early: users reconnect once when you move, "
     "so an earlier move means fewer people to reconnect.", VS),
    ("Scopes and approval belong to Composio's app.", "You do no review of your own, because the provider's approval sits with Composio's app, not with you. "
     "So you can adjust scopes only within what Composio's app is set up to request. If the provider blocks the sign-in after you add one{GOOGLE}, "
     "that scope may not be approved for the managed app. Composio's advice then: ask its support, or use your own app and complete the provider's verification for it.", SCOPES),
    ("White-labeling Composio's page does not need your own app.", "You can put your logo and name on Composio's Connect Link page while using a managed app. The provider's consent screen "
     "still shows Composio's app. Changing that takes your own app.", BRAND),
]
GATE = {"yes": "A review is required.", "no": "No review by the provider is required.", "not_found": ""}
T.env.globals.update(theirs=theirs, own_app=own_app, composio_says=composio_says, GATE=GATE, MANAGED=MANAGED)


def page(req, name, status=200, **ctx):
    return T.TemplateResponse(req, name, ctx, status_code=status)


def toolkit(g):
    return g["directory"]["url"].rsplit("/", 1)[-1]


T.env.globals["toolkit"] = toolkit


def md(g):
    ids, G = {c["id"]: c for c in g["claims"]}, g["guide"]

    def ev(l):
        return " " + "".join(f"[{i}]" for i in l) if l else " (our estimate)"
    o = [f"# {g['app']}: OAuth app setup and approval", "",
         f"Checked {g['checked']}. " + ("Library guide." if g["kind"] == "library" else "Written by an agent" + (", using a smaller model because the larger free models had used up their daily allowance," if g.get("light") else "") + " and not reviewed by a person. Each claim below carries its quote and source."), "",
          "## Do you need your own app?", "", own_app(g) + f" {g['directory']['url']} (directory copied {g['directory']['fetched']})", ""]
    o += [G["own_app_advice"], ""] if G["own_app_advice"] else []
    says = composio_says(g)
    o += [f"Composio's own page for {g['app']} says:", ""] + [f"- {c['claim']} [{c['id']}]" for c in says] + [""] if says else []
    if not says and g["directory"].get("name") and g["kind"] == "live":
        o += [f"Read Composio's page for {g['directory']['name']} before you start. It has Composio's own setup notes and any warning about its managed app, and this guide did not pick them up.", ""]
    if g["directory"]["status"] == "managed":
        o += ["Fastest route, with Composio's managed app: run the quickstart (" + QUICKSTART + "), ask your agent for one real task in this app, open the Connect Link it gives you and approve with a test account. Then check the access it asked for (its scopes, or the provider's own word for them) covers what you need. Our estimate: 15 to 30 minutes. No app for you to register and no provider review for you to pass. In general, Composio says managed apps work in production. " + VS, "", "When the managed app stops being enough:", ""]
        o += [f"- {a} {b} {u}" for a, b, u in managed_cases(g)] + [""]
    o += ["How the pieces fit: the provider's OAuth app gives you a client ID and a client secret. You put them into a Composio auth config (Composio calls one with your own app a custom auth config). Each of your users who connects through it becomes one connected account.", "",
          f"## Your own {g['app']} app: what it takes, in two stages", "", G["headline"], "", "Everything from here down is for setting up your own app.", "",
          "| | Difficulty | Your time and effort (our estimate) | Time you wait for approval |", "|---|---|---|---|"]
    for k, (n, who) in STAGE.items():
        f = G[k]
        effort = mins(f["hands_on_min_minutes"], f["hands_on_max_minutes"]) if g["kind"] == "library" or any(s["stage"] == k for s in G["steps"]) else "Not established: we found no steps for this stage"
        o.append(f"| **{n}.** {who} | {f['difficulty']} | {effort} | {wait_words(f, g['app'])}. {wait_why(f, g['app'])} |")
    split = who_does(g)
    o += ["", "What an agent can do for you, and where you take over:", ""]
    o += (["Every step in this guide is marked \"Only you\". The agent that wrote it read the docs and did not try the steps, so it could not judge what you could hand to an AI agent."] if split["all_yours"]
          else [f"- {label}: " + ", ".join(f"step {n}" for n in nums) for label, nums in split["rows"]] or ["We found no steps to split."])
    o += ["", f"Biggest likely blocker: {G['biggest_blocker']}{'' if G['biggest_blocker'].startswith('We could not') else ev(G['biggest_blocker_evidence'])}", ""]
    if (G.get("customer_gate") or {}).get("unlisted_limits"):
        o += [f"Before approval: {G['customer_gate']['unlisted_limits']}" + (ev(G["customer_gate"]["limits_evidence"]) if G["customer_gate"].get("limits_evidence") else ""), ""]
    o += [f"Where to start: {G['next_action']}", "", "## Requirements before you start", ""]
    o += [f"- {p['item']}: {p['why']} (for stage {1 if p['needed_for'] == 'test' else 2}){ev(p['evidence'])}" for p in G["prerequisites"]]
    if g.get("attempt"):
        o += ["", "## What an agent tested in a real account", "", g["attempt"]]
    o += ["", "## Steps", ""]
    if g["directory"]["status"] != "not_listed":
        o += ["**The Composio side, for your own app** (our estimate: 10 minutes, within the times above)", "",
              f"- In the Composio dashboard ({DASHBOARD}), open Auth Configs, click Create Auth Config, choose {g['directory']['name']} and choose to use your own credentials. That makes a custom auth config.",
              f"- Copy the redirect URL it shows into your provider app. Composio's docs show two, and both work: {REDIRECTS[0]} on its toolkit pages, {REDIRECTS[1]} on its newer pages. The provider and Composio must hold the same one. Paste the provider's client ID and client secret back into Composio, then create the auth config.",
              "- Composio exchanges the authorization code for tokens, then stores and refreshes them. You do not build that.",
              f"- Copy the auth config ID (like ac_1234abcd) and pass it whenever you create a session: `auth_configs={{\"{toolkit(g)}\": \"ac_...\"}}`. **Without the ID, you are testing Composio's app, not yours,** where it has one. {VS} To be sure, check that the sign-in screen shows your app's name.", ""]
    o += [f"{n}. **{s['title']}** [{WHO[s['who']]}; stage {1 if s['stage'] == 'test' else 2}] {s['detail']}{' ' + s['link'] if s['link'] else ''}{ev(s['evidence'])}{theirs(g, s)}" for n, s in enumerate(G["steps"], 1)]
    o += ["", "## Approval", ""]
    gate = G.get("customer_gate")
    if gate:
        o += [f"Before your users can connect: {GATE[gate['review_before_customers']]} {gate['what']}".replace("  ", " ") + (ev(gate["evidence"]) if gate["evidence"] else ""), ""]
        o += [f"Limits until then: {gate['unlisted_limits']}" + (ev(gate["limits_evidence"]) if gate.get("limits_evidence") else ""), ""] if gate["unlisted_limits"] else []
        o += [f"Separate, for a marketplace or store listing: {gate['listing_review']}", ""] if gate["listing_review"] else []
    trig, free = G["approval_trigger"], bool(gate) and gate["review_before_customers"] == "no"
    o += ["What triggers a review: " + trig["text"] + (ev(trig["evidence"]) if trig["evidence"] or not trig["text"].startswith("We ") else ""), "",
          "What to prepare:" if free else "What to submit:", ""]
    o += [f"- {i['text']}{ev(i['evidence'])}" for i in G["approval_submit"]] or ["- We found no submission rules."]
    o += ["", "What can still block you:" if free else "Why apps get rejected:", ""]
    o += [f"- {i['text']}{ev(i['evidence'])}" for i in G["approval_rejections"]] or ["- No review rules found. For other problems, see If you get stuck." if free else "- None published that we found."]
    o += ["", "## If you get stuck", ""]
    o += [f"- If you see: {b['see']} Do: {b['do']}{' Contact: ' + b['contact'] if b['contact'] else ''}{ev(b['evidence'])}" for b in G["blockers"]]
    o += ["", f"Message to send ({G['message']['send_to']}). Subject: {G['message']['subject']}", "", "```", G["message"]["body"], "```", "",
          "## Still uncertain: what we could not establish", ""]
    o += [f"- {u}" for u in G["unknowns"]] + ["", "## Evidence", ""]
    o += [f"- [{i}] {LABELS[c['label']]}: " + (f'"{c["quote"]}"' if c.get("quote") and same_words(c["claim"], c["quote"]) else c["claim"] + (f' "{c["quote"]}"' if c.get("quote") else "")) + (f" {c['url']}" if c.get("url") else "") + (f" ({c['note']})" if c["label"] == "tested" and c.get("note") else "") for i, c in ids.items()]
    return "\n".join(o) + "\n"


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    newest = {}
    for r in db.q("SELECT result FROM runs WHERE status='done' ORDER BY finished DESC LIMIT 40"):
        g = json.loads(r["result"])
        newest.setdefault(g["app"], g)
    recent = [g for g in newest.values() if g.get("rules") == agent.RULES][:6] if SHOW_RECENT else []  # unreviewed drafts stay off the front page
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
        how, g = lib.match(q)
        if how == "exact":
            return RedirectResponse(f"/g/{g['slug']}", 303)
        if how == "close":  # "Intuit QuickBooks": probably the library app, so offer it before spending a run
            return page(request, "exists.html", q=q, app=g["app"], slug=g["slug"], reviewed=True)
        for r in db.q("SELECT result FROM runs WHERE status='done' AND lower(query)=? AND finished>? ORDER BY finished DESC LIMIT 1", q.lower(), time.time() - 14 * 86400):
            if json.loads(r["result"]).get("rules") == agent.RULES:  # a guide written under older rules is not offered as current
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
    threading.Thread(target=agent.run_job, args=(run, q, bool(again)), daemon=True).start()
    return RedirectResponse(f"/run/{run}", 303)


@app.get("/run/{run}", response_class=HTMLResponse)
def show_run(request: Request, run: str):
    r = db.q("SELECT id, query, status, result, started, finished FROM runs WHERE id=?", run)
    if not r:
        return page(request, "message.html", 404, title="We don't have that run", text="The link may be mistyped. Start a new guide from the home page.")
    r = r[0]
    result = json.loads(r["result"] or "{}")
    if r["status"] == "done" or (r["status"] == "library" and result.get("slug")):
        return RedirectResponse(f"/g/{result['slug']}", 303)
    listing = directory.lookup(result.get("name") or "") if r["status"] == "no_oauth" else None
    return page(request, "run.html", r=r, result=result, now=time.time(), listing=listing)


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


FOLDED = {"Claim by claim": "Show every checked claim, guide by guide", "What we could not find out": "Show the open questions, guide by guide",
          "The rules code enforces": "Show the rules"}


def fold(body):
    """Long reference sections of a doc page sit behind a click, so the page reads as a summary first."""
    parts = re.split(r"(?=<h2>)", body)
    for i, part in enumerate(parts):
        m = re.match(r"<h2>(.*?)</h2>", part)
        if m and m.group(1) in FOLDED:
            head, rest = part[:m.end()], part[m.end():]
            intro, sep, more = rest.partition("</p>") if rest.lstrip().startswith("<p>") else ("", "", rest)  # the first paragraph stays in view
            parts[i] = f'{head}{intro}{sep}<details class="fold"><summary>{FOLDED[m.group(1)]}</summary>{more}</details>'
    return "".join(parts)


def doc_page(request, name, title):
    p = ROOT.parent / "docs" / name
    body = fold(MarkdownIt("commonmark", {"html": False}).enable("table").render(p.read_text())) if p.exists() else ""
    return page(request, "doc.html", title=title, body=body)


@app.get("/checks", response_class=HTMLResponse)
def checks(request: Request):
    return doc_page(request, "checks.md", "What was checked")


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
