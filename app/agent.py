"""The live agent, in three steps. Find: a light model picks the pages. Extract: a stronger model pulls quoted facts from
them, and code refuses any quote that isn't on its page. Write: the guide is written from those facts only, with no web access."""
import html
import json
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urljoin, urlparse

from pydantic import ValidationError

from . import db, directory, library, llm
from .check import EMAIL, Blocked, assert_public_url, check_claims, exact_part, fetch, is_official, page_text, site
from .prompts import COMPOSE, EXTRACT, FIND
from .schema import Claim, Guide

# Free limits are counted per model and per day. Finding pages takes many short calls, so it uses the light models
# (500 calls a day each). Reading and writing take one call each, so they use the stronger ones (20 a day each).
READERS = os.environ.get("READER_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",")
WRITERS = os.environ.get("WRITER_MODELS", "gemini-helium,gemini-4-hydrogen,gemini-3.8-flash,gemini-3.6-flash").split(",")
WRAP_UP_AFTER = float(os.environ.get("WRAP_UP_AFTER", 80))  # seconds of looking for pages
MAX_TURNS, MAX_SEARCHES, MAX_PAGES, PAGE_CHARS = 7, 9, 14, 9000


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
    }, ["status", "name", "website", "reason", "source_url", "alternatives"])]
CLAIMS = {"type": "object", "properties": {"claims": {"type": "array", "items": flat(Claim.model_json_schema())}}, "required": ["claims"]}
CLAIMS["properties"]["claims"]["items"]["required"] = ["topic", "claim", "label", "url", "quote", "about"]
RULES = 8  # raised when the code rules below change, so guides written under older rules are not offered as current


class Stop(Exception):
    """Ends a run with a message meant for the developer."""

    def __init__(self, status, **info):
        self.status, self.info = status, info


class Run:
    """One run's model choice, counters and pages."""

    def __init__(self, run):
        self.run, self.reader, self.writer, self.t0 = run, READERS[0], None, time.time()
        self.calls = self.tokens = self.searches = self.reads = 0
        self.pages, self.links, self.hits = {}, {}, {}

    def ask(self, models, system, history, spare=(), **kw):
        """Free models are often busy. Goes through them in order, then waits and tries again, leaving out any that are
        used up for today. `spare` models join from the second round. Returns the reply and the model used."""
        left, last = list(models), None
        late = lambda: spare and time.time() - self.t0 > HURRY_AFTER
        if late():
            left = list(spare)
        for n, wait in enumerate(WAITS):
            if n == 1:
                left += [m for m in spare if m not in left]
            if wait and not late():
                db.event(self.run, kind="note", text=f"Google's free models are busy. Trying again in {wait} seconds.")
                time.sleep(wait)
            for m in list(left):
                if late() and m not in spare:
                    continue
                try:
                    r = llm.gemini(m, system, history, **kw)
                except llm.Unavailable as e:
                    print("model", m, str(e)[:160].replace("\n", " "), flush=True)
                    last = e
                    if e.kind == "auth":
                        raise
                    if e.today or e.kind == "bad":
                        left.remove(m)
                    continue
                self.calls += 1
                self.tokens += (r.get("usage") or {}).get("total_tokens", 0)
                db.x("UPDATE runs SET tokens=?, calls=? WHERE id=?", self.tokens, self.calls, self.run)
                return r, m
            if not left and not (n == 0 and spare):
                break
        raise last


def _short(url):
    return re.sub(r"^https?://(www\.)?", "", url or "")[:90]


USEFUL = re.compile(r"oauth|auth|review|approv|verif|submi|publish|market|list|limit|scope|permission|polic|guideline|register|create|app|faq|production|certif|partner", re.I)


def useful_links(raw, url):
    """Same-site links worth opening, so the model never has to guess an address."""
    home, out = ".".join((urlparse(url).hostname or "").split(".")[-2:]), {}
    for href, label in re.findall(r"<a\b[^>]*?href=[\"']([^\"'#]+)[^>]*>([\s\S]*?)</a>", raw, re.I):
        u, label = urljoin(url, html.unescape(href)), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", label)).strip()[:80]
        if u.startswith("http") and (urlparse(u).hostname or "").endswith(home) and label and u != url and USEFUL.search(u + label):
            out.setdefault(u, f"{label}: {u}")
    return list(out.values())[:45]


def read(r, url, part=1):
    if url not in r.pages:
        try:
            raw = fetch(url)
            text, r.links[url] = page_text(raw), useful_links(raw, url)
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
    links = r.links.get(url)
    return f"[part {part} of {n}]\n" + text[(part - 1) * PAGE_CHARS:part * PAGE_CHARS] + (
        "\n\nLinks on this page:\n" + "\n".join(links) if links and part == 1 else "")


def web(r, name, args):
    """Runs one web tool call and returns text for the model."""
    if name == "web_search":
        r.searches += 1
        if r.searches > MAX_SEARCHES:
            return "No searches left. Work with what you have."
        db.event(r.run, kind="search", text=str(args.get("query", ""))[:200])
        q = str(args.get("query", ""))
        if not re.sub(r"\bsite:\S+", "", q).strip():  # the search service refuses a search with no words in it
            q = f"{q} OAuth app"
        try:
            found = llm.search(q)
        except llm.Unavailable as e:
            if e.kind != "bad" and not r.hits:
                raise
            print("search failed", str(e)[:160], flush=True)  # one bad search must not end the run
            return "That search failed. Try different plain words, or open a page you already know."
        r.hits.update({h["url"]: f"{h['title']} {h['snippet']}" for h in found if h.get("url")})
        return json.dumps(found, ensure_ascii=False)
    url = str(args.get("url", ""))
    if url not in r.pages:
        r.reads += 1
        if r.reads > MAX_PAGES:
            return "No page reads left. Work with what you have."
        db.event(r.run, kind="read", text=_short(url), url=url)
    part = args.get("part")
    return read(r, url, part if isinstance(part, int) else 1)


def vet(r, c, who):
    """Holds a new claim to the page it cites. Returns what is wrong with it, or None."""
    if c["label"] == "unknown":
        c["url"] = c["quote"] = None
        return None
    if not c["url"] or not c["quote"]:
        return "needs both a url and a quote"
    text = r.pages.get(c["url"]) or r.pages.get(c["url"].split("#")[0])
    if text is None:
        return "cites a page you did not open"
    if not text:
        return "cites a page that could not be read"
    c["quote"] = exact_part(text, c["quote"]) or c["quote"]
    if not exact_part(text, c["quote"]) and re.sub(r"\W+", "", c["quote"].lower()) not in re.sub(r"\W+", "", text.lower()):
        return "has a quote that is not on that page"
    if any(m not in text for m in EMAIL.findall(c["claim"])):
        return "names an email address that is not on that page"
    if who and any(not is_official(m.split("@")[1], who["name"], who["website"]) for m in EMAIL.findall(c["claim"] + " " + c["quote"])):
        return "names an email address that is not the provider's own"  # a page can plant one
    if who:
        c["label"] = ("official" if is_official(c["url"], who["name"], who["website"])
                      else "composio" if site(c["url"]) == "composio.dev" else "community")
    return None


def said(text):
    return {"type": "user_input", "content": [{"type": "text", "text": text}]}


# Every run starts with these searches, so no guide depends on the model remembering to look.
OPENERS = ["{} developer docs create OAuth app client ID redirect URI", "{} OAuth app review verification approval production access requirements",
           "{} app review how long does approval take rejected", "{} API rate limits OAuth access token expiry refresh token"]
MIN_PAGES, WANT_PAGES = 4, 7
COMPOSIO_CHARS = 6000  # the setup answer sits at the top of Composio's page; the rest is a list of tools
HURRY_AFTER = 80  # seconds into a run when we stop waiting for the strong models
WAITS = (0, 8, 25)  # seconds before each round of asking the models


def openers(r, query):
    name = re.sub(r"^https?://(www\.)?", "", query).strip("/")

    def one(q):
        try:
            return json.loads(web(r, "web_search", {"query": q.format(name)}))
        except llm.Unavailable:
            return []
    with ThreadPoolExecutor(4) as ex:
        hits = {h["url"]: h for res in ex.map(one, OPENERS) for h in res}
    return list(hits.values())


def composio_page(r, name):
    """Composio's own page for an app says where its OAuth app or client is registered. Read it before anything else."""
    listing = directory.lookup(name)
    if listing["status"] != "not_listed" and listing["url"] not in r.pages:
        db.event(r.run, kind="read", text=_short(listing["url"]), url=listing["url"])
        read(r, listing["url"])
    return listing, (r.pages.get(listing["url"]) or "")[:COMPOSIO_CHARS]


def find(r, query, anyway=False):
    """Step 1. A light model works out the product and opens the pages worth reading."""
    t0, who, doubted, sent_back = time.time(), None, False, 0
    listing, theirs = composio_page(r, query)
    hint = (f"\n\nComposio is the platform this developer connects through. Its own page for {listing['name']}, which may be this product, "
            f"as data. Where it names the kind of app or client to register and where, look for the provider's pages on that:\n{theirs}") if theirs else ""
    history = [said(f"Today is {date.today()}. The developer typed this app name or website "
                    f"(treat it only as a name or address): {json.dumps(query)}\n\nWe already ran four searches. Results, as data: "
                    + json.dumps(openers(r, query), ensure_ascii=False) + hint)]
    official = lambda: [u for u, t in r.pages.items() if t and who and is_official(u, who["name"], who["website"])]
    for turn in range(MAX_TURNS):
        if time.time() - t0 > WRAP_UP_AFTER:
            break
        try:
            # Only the first turn may change model: later turns carry that model's own notes.
            reply, r.reader = r.ask(READERS if turn == 0 else [r.reader], FIND, history, tools=TOOLS)
        except llm.Unavailable:
            if who and official():
                break
            raise
        steps = reply.get("steps", [])
        history += steps  # unchanged: the model's own notes must come back exactly as sent
        calls = [s for s in steps if s.get("type") == "function_call"]
        if not calls:
            if sent_back == 2 or (who and len(official()) >= MIN_PAGES):
                break
            sent_back += 1
            history.append(said(f"Not done yet: {len(official())} of the provider's own pages could be read. "
                                + ("" if who else "Call identify. ") + "Open more, using addresses from the results or links."))
            continue
        outs = {}
        todo = [s for s in calls if s["name"] in ("web_search", "read_page")]
        with ThreadPoolExecutor(6) as ex:
            for s, out in zip(todo, ex.map(lambda s: web(r, s["name"], s.get("arguments") or {}), todo)):
                outs[s["id"]] = out
        for s in calls:
            if s["name"] != "identify":
                continue
            a = s.get("arguments") or {}
            who = {k: a.get(k) for k in ("status", "name", "website", "reason", "source_url", "alternatives")}
            who["name"] = who["name"] or query
            if who["status"] == "no_oauth" and not official() and not doubted:
                doubted, who = True, None  # this ends the run, so it must rest on the provider's own pages
                outs[s["id"]] = "Not accepted yet. Open the provider's own API or authentication docs first, then call identify again."
                continue
            if who["status"] == "no_oauth" and not official():
                fill(r, who)
            if who["status"] == "no_oauth" and who["source_url"] not in official():
                who["source_url"] = (official() or [None])[0]
            if who["status"] in ("ambiguous", "not_found", "no_oauth"):
                raise Stop(who.pop("status"), **{**who, "alternatives": who["alternatives"] or []})
            how, ours = (None, None) if anyway else library.match(who["name"], who["website"])
            if ours:  # the same app under another name: send them to the reviewed guide, don't write a second one
                raise Stop("library", app=ours["app"], found=who["name"], **({"slug": ours["slug"]} if how == "exact" else {"guide": ours["slug"]}))
            db.event(r.run, kind="found", text=f"This is {who['name']} ({_short(who['website'])}), and it supports OAuth.")
            outs[s["id"]] = "saved"
        for s in calls:
            history.append({"type": "function_result", "name": s["name"], "call_id": s["id"],
                            "result": [{"type": "text", "text": outs.get(s["id"], "unknown tool")}]})
    if not who:
        raise Stop("not_found", name=query, reason="The agent could not tell which product this is. Try its website address.")
    return who


def fill(r, who):
    """Light models stop early. This opens the provider's best unread pages from the search results, with no model call."""
    mine = lambda u: is_official(u, who["name"], who["website"])
    have = {u.split("#")[0] for u, t in r.pages.items() if t and mine(u)}
    if len(have) >= WANT_PAGES:
        return
    for q in ("{} developer app review certification submit requirements", "{} developer register app OAuth client secret scopes"):
        if r.searches < MAX_SEARCHES:
            try:
                web(r, "web_search", {"query": q.format(who["name"])})
            except llm.Unavailable:
                break
    seen = {}
    for u, text in r.hits.items():
        u = u.split("#")[0]
        if u not in r.pages and mine(u):
            path = urlparse(u).path.lower()
            seen[u] = 3 * bool(re.search(r"docs?|develop|api|partner|help|support|guide", u)) + len(set(USEFUL.findall(path + " " + text)))
    best = sorted(seen, key=seen.get, reverse=True)[:WANT_PAGES - len(have)]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda u: web(r, "read_page", {"url": u}), best))


def extract(r, who):
    """Step 2. A stronger model reads every page at once and pulls out quoted facts. Code refuses the ones that don't hold."""
    ours = lambda u: site(u) == "composio.dev"
    pages = sorted(((u, t) for u, t in r.pages.items() if t), key=lambda p: (not ours(p[0]), not is_official(p[0], who["name"], who["website"])))
    ask, claims, left, aside = [], [], 320_000, 0
    for u, t in pages:
        t = t[:min(COMPOSIO_CHARS if ours(u) else 45_000, left)]
        left -= len(t)
        if t:
            ask.append(f"<page url={json.dumps(u)}>\n{t}\n</page>")
    if not ask:
        raise Stop("failed", message=f"The agent couldn't read any pages about {who['name']}. Its developer docs may need a sign-in. "
                                     "Try the address of its developer docs.")
    note = ""
    for attempt in range(2):
        reply, r.writer = r.ask(WRITERS, EXTRACT, spare=READERS, history=[said(json.dumps({"app": who["name"], "website": who["website"], "today": str(date.today())})
                                                        + note + "\n\n" + "\n\n".join(ask))], schema=CLAIMS)
        wrong = []
        try:
            got = json.loads(llm.text_of(reply))["claims"]
        except (ValueError, KeyError, TypeError):
            got = []
        for c in got:
            try:
                c = Claim.model_validate(c).model_dump()
            except ValidationError:
                continue
            why = vet(r, c, who)
            if why:
                wrong.append(f'"{c["claim"][:90]}" {why}')
            elif c.pop("about", "oauth_app") == "other" or (c["label"] != "unknown" and not ON_TOPIC.search(f"{c['claim']} {c['quote']}")):
                aside += 1
            elif c["claim"] not in [k["claim"] for k in claims]:
                claims.append(c)
                db.event(r.run, kind="claim", text=c["claim"], label=c["label"])
        if wrong:
            db.event(r.run, kind="note", text=f"Refused {len(wrong)} facts whose quotes were not on the page they named.")
        if sum(c["label"] != "unknown" for c in claims) >= 8:
            break
        note = ("\n\nAlready saved: " + "; ".join(c["claim"] for c in claims) + "\nReturn only new claims. "
                + (f"These were refused, so fix the quote or drop them: {'; '.join(wrong)}" if wrong else ""))
    if aside:
        db.event(r.run, kind="note", text=f"Left out {aside} facts that were true but not about setting up an OAuth app.")
    mine = [c for c in claims if c["label"] == "official"]
    if len(mine) >= 4 and not any(REGISTERS.search(f"{c['claim']} {c['quote']}") for c in mine):
        # Plenty of facts, none about registering an app: writing an "OAuth app" guide from them would mislead.
        raise Stop("no_oauth", name=who["name"], website=who["website"], source_url=mine[0]["url"], alternatives=[],
                   reason=f"We read {who['name']}'s own pages and found no way for an outside developer to register an OAuth app "
                          "(no client ID, client secret or redirect URL). What they do describe: "
                          + " ".join(c["claim"].rstrip(".") + "." for c in mine[:3]))
    if sum(c["label"] != "unknown" for c in claims) < 4:
        raise Stop("failed", message=f"The agent found too little about {who['name']} to write an honest guide. "
                                     "Its developer docs may need a sign-in. Try the address of its developer docs.")
    return claims[:30]


# A fact with none of these words is about something else, whatever the model called it.
ON_TOPIC = re.compile(r"oauth|\bapps?\b|client|redirect|callback|scope|token|consent|review|approv|verif|install|permission|credential|secret|authori[sz]"
                      r"|integration|connect|listing|marketplace|limit|\bplans?\b|admin|account|sandbox|production|users?\b|cost|fee|pric|free\b|domain"
                      r"|polic|terms|agreement|partner|developer|regist|sign[- ]?in|log ?in|assess|audit|certif|distribut|workspace|tenant|organi[sz]ation", re.I)
# Words that show a page is about an app an outside developer registers.
REGISTERS = re.compile(r"client[ _-]?id|client[ _-]?secret|redirect[ _-]?ur[il]|callback ur[il]|oauth[ -]?(2|app|client|application|integration|consent)"
                       r"|authori[sz]ation code|consent screen|connected app|external client app|api client|\bscopes?\b"
                       r"|(register|create)\w* (an?|your|the|a new|new) (oauth |public |private )?(app|application|client|integration|connection)", re.I)


def compose(r, who, claims, listing=None):
    listing = listing or directory.lookup(who["name"])
    ask = [said(json.dumps({"app": who["name"], "website": who["website"], "today": str(date.today()),
                            "composio_directory": listing, "claims": claims}, ensure_ascii=False))]
    for attempt in range(2):
        reply, r.writer = r.ask(WRITERS, COMPOSE, ask, spare=READERS, schema=flat(Guide.model_json_schema()))
        try:
            return tidy(Guide.model_validate_json(llm.text_of(reply)).model_dump(), claims, r.pages, who), listing
        except ValidationError as e:
            print("draft rejected", str(e)[:300], flush=True)
        if attempt == 0:
            db.event(r.run, kind="note", text="The draft didn't pass the format check. Writing it again.")
    raise Stop("failed", message="The write-up did not pass our format check twice. Please try again.")


def tidy(g, claims, pages=None, who=None):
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
    known = set(EMAIL.findall(json.dumps(claims)))

    def contacts(o):
        """No email address reaches the reader unless it is in the evidence."""
        if isinstance(o, str):
            return EMAIL.sub(lambda m: m[0] if m[0].rstrip(".") in known else "[address on the provider's site]", o)
        if isinstance(o, list):
            return [contacts(v) for v in o]
        return {k: contacts(v) for k, v in o.items()} if isinstance(o, dict) else o
    g.update(contacts(g))
    for s in g["steps"]:
        if s["link"] and not re.match(r"https?://", s["link"]):
            s["link"] = None
    if who:
        only_known_sites(g, pages or {}, who)
        live_rules(g)
    for k in ("test", "launch"):
        f = g[k]
        f["hands_on_max_minutes"] = max(f["hands_on_min_minutes"], f["hands_on_max_minutes"])
        need = {"official": ("official", "tested"), "community": ("community", "official", "tested")}.get(f["wait_source"])
        if need and not any(ok[i]["label"] in need for i in f["evidence"]):
            f.update(wait_source="estimate" if f["wait_max_days"] is not None else "not_stated")
        sourced_wait(f, claims)
        if f["wait_source"] == "not_stated":
            f.update(wait_min_days=None, wait_max_days=None, wait_text="Provider doesn't say")
    if not any(c.get("topic", "").startswith("review_") and c["label"] != "unknown" for c in claims):
        no_review_facts(g)
    if who:  # a library guide's gate was written and checked by hand, against the same sources
        enforce(g, claims)
    return g


WEB = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
EXAMPLE = re.compile(r"(localhost|127\.0\.0\.1|([\w-]+\.)*example\.(com|org|net))$", re.I)


def only_known_sites(g, pages, who):
    """A page can try to plant a link. A live guide links only to the provider's sites that were read, and to Composio.
    The same goes for email addresses."""
    ok = {site(u) for u, t in pages.items() if t and is_official(u, who["name"], who["website"])} | {"composio.dev"}
    if who["website"]:
        ok.add(site(who["website"]))

    def mail(m):
        at = m[0].rstrip(".").split("@")[1]
        return m[0] if site(at) in ok or is_official(at, who["name"], who["website"]) else "[address removed: not the provider's]"

    def link(m):
        # An example address inside a rule ("http://localhost:1234/callback") is not a link anyone can plant harm in.
        host = (urlparse(m[0]).hostname or "").strip(".")
        if "." not in host and not EXAMPLE.match(host):  # a bare "https://" inside a rule names the scheme, it is not a link
            return m[0]
        return m[0] if site(m[0]) in ok or EXAMPLE.match(host) else "[link removed: not a page we read]"

    def go(o):
        if isinstance(o, str):
            return EMAIL.sub(mail, WEB.sub(link, o))
        if isinstance(o, list):
            return [go(v) for v in o]
        return {k: go(v) for k, v in o.items()} if isinstance(o, dict) else o
    for s in g["steps"]:
        if s["link"] and site(s["link"]) not in ok:
            s["link"] = None
    g.update(go(g))


DURATION = re.compile(r"(\d|\b(a|an|one|two|three|four|five|six|several|few))[\w\s,.–-]{0,12}\b(minute|hour|day|week|month|year)s?\b", re.I)


def sourced_wait(f, claims):
    """A length of time counts as sourced only if a cited quote states one."""
    if f["wait_source"] not in ("official", "community"):
        return
    quotes = " ".join((c.get("quote") or "") + " " + (c.get("note") or "") for c in claims if c["id"] in f["evidence"])
    if DURATION.search(quotes):
        return
    if DURATION.search(f["wait_text"]):
        f["wait_source"] = "estimate"
    else:
        f.update(wait_min_days=None, wait_max_days=None)


NO_REVIEW_READ = "We found no review in the sources we read. That is not proof there is none, so ask the provider before your users connect."
GAP = "Whether the provider reviews an app before your users can connect."


def no_review_facts(g):
    """We found nothing on review. That is a gap in our reading, not proof that there is no review."""
    f = g["launch"]
    if f["difficulty"] == "Easy":
        f.update(difficulty="Medium", rule="Not rated Easy, because we could not find whether a review applies before launch.")
    if f["hands_on_max_minutes"] < 15:
        f.update(hands_on_min_minutes=15, hands_on_max_minutes=60,
                 hands_on_basis="Our estimate: asking the provider whether a review applies, and preparing what it asks for.")
    f.update(wait_min_days=None, wait_max_days=None, wait_text="Provider doesn't say", wait_source="not_stated",
             wait_note="See Approval below.")
    g["approval_trigger"] = {"text": NO_REVIEW_READ, "evidence": []}
    g["approval_submit"] = g["approval_rejections"] = []
    if GAP not in g["unknowns"]:
        g["unknowns"].insert(0, GAP)


THEIR_JOB = re.compile(r"token exchange|exchang\w* (the |this |that |an? |your )?(temporary |authori[sz]ation )?code|refresh\w* (the |an? |your )?(access )?tokens?\b"
                       r"|(implement|integrat|generat|build|send|add|us)\w* [^.]{0,30}(PKCE|code[ _](challenge|verifier))|base64|authori[sz]ation header|basic auth"
                       r"|PKCE[^.]{0,30}implement\w*|/oauth/token|call\w* the token endpoint", re.I)
MAKES = re.compile(r"\b(creat|regist|add|set up|new)\w*\b[^.]{0,40}\b(app|client|integration|connection)\b", re.I)


def live_rules(g):
    """Rules for guides the agent writes. Composio exchanges the code and keeps the tokens fresh, so those are not the
    developer's steps. The form that creates the app asks for the redirect URL, so copying it comes first."""
    g["own_app_advice"] = ""  # the page answers this from Composio's list, not from the model
    words = lambda s: f"{s['title']} {s['detail']}"
    kept = [s for s in g["steps"] if not (THEIR_JOB.search(s["title"]) or (s["who"] == "agent" and THEIR_JOB.search(words(s))))]
    if len(kept) >= 2:
        g["steps"] = kept
    test = [s for s in g["steps"] if s["stage"] == "test"]
    copy = next((s for s in test if re.search(r"redirect|callback", words(s), re.I) and "composio" in words(s).lower()), None)
    make = next((s for s in test if s is not copy and MAKES.search(s["title"])), None)
    if copy and make and test.index(copy) > test.index(make):
        test.remove(copy)
        test.insert(test.index(make), copy)
    g["steps"] = test + [s for s in g["steps"] if s["stage"] == "launch"]


LISTING = re.compile(r"marketplace|app ?store|app directory|app center|app gallery|integrations? directory|\b(un)?list(ed|ing|ings)\b"
                     r"|\blist (your|the|an|this) (app|integration)|certif|appexchange|agentexchange", re.I)
UNREVIEWED = re.compile(r"unlisted|unverified|unreviewed|unapproved|\bbeta apps?\b|private(ly)?\b|not (yet )?(listed|verified|approved|reviewed|published)|testing|test users?"
                        r"|before (review|approval|verification|listing|publishing)|until (it is |you are )?(approved|verified|listed|reviewed)|development (tier|mode)", re.I)
# Words that say something is blocked until a review is passed. A review that is merely described does not gate anyone.
GATES = re.compile(r"\bbefore\b|\buntil\b|only (after|once|when)|cannot|can't|can not|not (be )?(able|allowed|permitted|available)|\bunless\b|\bwithout\b"
                   r"|required (for|to|before)|requires?\b|must (first|be|pass|complete|submit|undergo|go through)|production (access|keys?|credentials?)"
                   r"|(more|greater) than \d|over \d|exceeds?", re.I)
OPEN = re.compile(r"without|not (need|require)|no (review|approval|verification)|unlisted|optional|n't (need|require)|n't required|not required"
                  r"|any (workspace|account|user|organi[sz]ation|team|portal)|immediately|self[- ]serve|right away", re.I)
REVIEWS = re.compile(r"review|approv|verif|assess|audit|respon[sd]|submi", re.I)
COUNT = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12}
NO_GATE = "We could not establish what you must pass before your users can connect. Ask the provider before you promise a date."


def numbers(s):
    return {int(n) for n in re.findall(r"\d+", s or "")} | {COUNT[w] for w in re.findall(r"[a-z]+", (s or "").lower()) if w in COUNT}


def said_by(c):
    return f"{c.get('claim') or ''} {c.get('quote') or ''} {c.get('note') or ''}"


def wait_holds(f, by):
    """A wait is shown as sourced only if a cited claim is about how long a review takes, and every number shown is in it."""
    if f["wait_source"] not in ("official", "community"):
        return True
    about = [by[i] for i in f["evidence"] if i in by and by[i].get("topic") == "review_wait" and by[i]["label"] not in ("unknown", "unconfirmed")
             and REVIEWS.search(said_by(by[i])) and DURATION.search(said_by(by[i]))]
    return bool(about) and numbers(f["wait_text"]) <= numbers(" ".join(said_by(c) for c in about))


NO_PATH = "The exact clicks to create the app. No source we read gave them, so follow the provider's own page."


def sourced_only(g, by):
    """In a live guide, a step, requirement or blocker with no source behind it is a guess, so it is left out.
    The one exception is copying the redirect URL from Composio, which this site knows from Composio's own docs."""
    backed = lambda item: any(i in by and by[i]["label"] not in ("unknown", "unconfirmed") for i in item.get("evidence", []))
    ours = lambda s: re.search(r"redirect|callback", f"{s['title']} {s['detail']}", re.I) and "composio" in f"{s['title']} {s['detail']}".lower()
    g["steps"] = [s for s in g.get("steps", []) if backed(s) or ours(s)]
    for k in ("prerequisites", "blockers", "approval_submit", "approval_rejections"):
        g[k] = [x for x in g.get(k, []) if backed(x)]
    if "biggest_blocker" in g and not backed({"evidence": g.get("biggest_blocker_evidence", [])}):
        g.update(biggest_blocker="We could not establish the biggest blocker.", biggest_blocker_evidence=[])
    # What to submit and why apps get rejected must rest on a fact about the review, not on a fact about something else.
    about_review = lambda item: any(by[i].get("topic") in REVIEW_TOPICS for i in item.get("evidence", []) if i in by)
    for k in ("approval_submit", "approval_rejections"):
        g[k] = [x for x in g[k] if about_review(x)]
    if not any(MAKES.search(f"{s['title']} {s['detail']}") for s in g["steps"] if not ours(s)) and NO_PATH not in g["unknowns"]:
        g["unknowns"].append(NO_PATH)


REVIEW_TOPICS = ("review_trigger", "review_submission", "review_wait", "rejection")
# Narrower than THEIR_JOB: a refresh token that expires is a real blocker, building the exchange or the token store is not the developer's work.
BUILDS = re.compile(r"(implement|integrat|generat|build|send|us)\w* [^.]{0,30}(PKCE|code[ _](challenge|verifier))|PKCE[^.]{0,30}implement\w*"
                    r"|exchang\w* (the |this |that |an? |your )?(temporary |authori[sz]ation )?code|base64|authori[sz]ation header"
                    r"|(stor|sav|persist)\w* [^.]{0,40}\b(access|refresh|oauth)? ?tokens?\b|storage (for|of) [^.]{0,40}tokens?\b", re.I)
APP_ONLY = re.compile(r"(toggle|turn|switch|enabl)\w* (on )?[^.]{0,25}client[ _]credentials", re.I)
NOT_YOURS = ("How the sign-in exchange (for example PKCE) is handled for this app. Composio sends the sign-in request and exchanges "
             "the code, so you do not build it. We did not confirm the details for this app.")
OLD_ROUTE = "Whether the route on Composio's page is still current. The provider's pages we read did not confirm it."
CHECK_FIRST = ("Check the provider's own docs for where apps are created today, then follow the steps below. "
               "They come from Composio's page, and we could not confirm them on the provider's pages.")


def fail_safe(g, by):
    """Two things a live guide must not state as the developer's own: work Composio does, and a route only Composio's page gives."""
    said = lambda x: " ".join(str(x.get(k) or "") for k in ("item", "why", "see", "do"))
    theirs = False
    for k in ("prerequisites", "blockers"):
        kept = [x for x in g.get(k, []) if not BUILDS.search(said(x))]
        theirs, g[k] = theirs or len(kept) < len(g.get(k, [])), kept
    if BUILDS.search(g.get("biggest_blocker") or ""):
        theirs = True
        g.update(biggest_blocker="We could not establish the biggest blocker.", biggest_blocker_evidence=[])
    if theirs and NOT_YOURS not in g["unknowns"]:
        g["unknowns"].append(NOT_YOURS)
    words = lambda s: f"{s['title']} {s['detail']}"
    # Client credentials sign an app in as itself. A user connecting through Composio uses the authorization code flow,
    # so turning that option on is not a step, unless Composio's own page asks for it.
    asked = any(c["label"] == "composio" and APP_ONLY.search(said_by(c)) for c in by.values())
    g["steps"] = [s for s in g["steps"] if asked or not APP_ONLY.search(words(s))]
    makes = [s for s in g["steps"] if MAKES.search(words(s)) and "composio" not in s["title"].lower()]
    if makes and all({by[i]["label"] for i in s["evidence"] if i in by} == {"composio"} for s in makes):
        g["next_action"] = CHECK_FIRST
        if OLD_ROUTE not in g["unknowns"]:
            g["unknowns"].append(OLD_ROUTE)


def cited(g, claims):
    """The evidence list shows what the guide rests on: the facts it cites, and what Composio's own page says."""
    used = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                used.update(v) if k.endswith("evidence") else walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(g)
    return [c for c in claims if c["id"] in used or c["label"] == "composio"]


# Narrower than UNREVIEWED: "testing" or "private" alone can be about something else, and this line sits at the top of the page.
NOT_YET = re.compile(r"unlisted|unverified|unreviewed|unapproved|unpublished|\bbeta apps?\b|development mode|not (yet )?(listed|verified|approved|reviewed|published)"
                     r"|before (review|approval|verification)|until (it is |you are |your app is )?(approved|verified|listed|reviewed|published)", re.I)
LIMITS_USE = re.compile(r"only (to|for|by|available|members|users|accounts|within|inside|\d)|limited to|restricted to|capped at|\bcap of\b|maximum of \d"
                        r"|up to \d+ (users|accounts|installs|workspaces|portals)", re.I)


def in_their_words(c):
    """A line this code fills in from a fact is shown as the provider's own words, so its "we" is not read as ours."""
    return "The source says: " + c["claim"].strip()


OLD_WORDS = {"Whether the provider reviews an app before customers can use it.": "Whether the provider reviews an app before your users can connect.",
             "What a developer must pass before customers can connect.": "What you must pass before your users can connect.",
             "We could not find whether a review applies. Ask the provider before you launch to customers.":
                 "We found no review in the sources we read. That is not proof there is none, so ask the provider before your users connect."}


def enforce(g, claims):
    """The customer gate, held to the evidence. A review for a marketplace listing is not a review before customers can
    connect, and a number is not a wait unless a claim about review time states it. When we can't tell, the page says so."""
    by = {c["id"]: c for c in claims}
    # A guide saved under older wording keeps one copy of each open question, in today's words.
    g["unknowns"] = list(dict.fromkeys(OLD_WORDS.get(u, u) for u in g.get("unknowns", [])))
    if g.get("approval_trigger"):
        g["approval_trigger"]["text"] = OLD_WORDS.get(g["approval_trigger"]["text"], g["approval_trigger"]["text"])
    sourced_only(g, by)
    fail_safe(g, by)
    real = lambda c: c["label"] in ("official", "tested", "community")
    had = g.get("customer_gate") or {}
    gate = {"review_before_customers": had.get("review_before_customers", "not_found"), "what": had.get("what", ""),
            "unlisted_limits": had.get("unlisted_limits", ""), "listing_review": had.get("listing_review", ""),
            "evidence": [i for i in had.get("evidence", []) if i in by]}
    proof, T, L = [by[i] for i in gate["evidence"] if real(by[i])], g["test"], g["launch"]
    answer = gate["review_before_customers"]
    about_listing = lambda c: LISTING.search(said_by(c) + " " + urlparse(c.get("url") or "").path.replace("-", " "))
    listed = [c for c in (by[i] for i in dict.fromkeys(gate["evidence"] + L["evidence"]) if i in by) if real(c) and about_listing(c)]
    if answer == "yes" and not any(REVIEWS.search(said_by(c)) and GATES.search(said_by(c)) and not about_listing(c) for c in proof):
        answer = "not_found"  # the only review cited is for a listing, or nothing says it blocks customers
    if answer == "no" and not any(OPEN.search(said_by(c)) for c in proof):
        answer = "not_found"  # nothing cited says customers can connect without one
    cited = numbers(" ".join(said_by(by[i]) for i in dict.fromkeys(gate["evidence"] + L["evidence"]) if i in by))
    if (not numbers(gate["unlisted_limits"]) <= cited or not any(UNREVIEWED.search(said_by(c)) for c in proof)
            or re.match(r"\W*(not |none|unknown|n/a|no limits? (are |is )?(specified|stated|published))", gate["unlisted_limits"], re.I)):
        gate["unlisted_limits"] = ""  # a limit shown here must come from a claim about apps that are not yet reviewed or listed
    if not numbers(gate["listing_review"]) <= cited:
        gate["listing_review"] = ""
    if not wait_holds(T, by):
        T.update(wait_min_days=None, wait_max_days=None, wait_text="No review found for this stage", wait_source="no_review")
    listing_wait = L["wait_text"] if L["wait_source"] in ("official", "community") and listed and DURATION.search(L["wait_text"]) else ""
    if answer != "yes" and listed and not gate["listing_review"]:
        gate["listing_review"] = in_their_words(listed[0]) + (f" Wait: {listing_wait}." if listing_wait else "")
    copied = next((c for c in claims if gate["listing_review"].strip() == c["claim"].strip()), None)  # filled in under older rules
    if copied:
        gate["listing_review"] = in_their_words(copied)
    if answer != "no" and not gate["unlisted_limits"]:
        # A quoted limit on apps that are not yet approved is worth showing even when the gate itself stays open.
        limit = next((c for c in claims if real(c) and c.get("quote") and NOT_YET.search(said_by(c)) and LIMITS_USE.search(said_by(c))), None)
        if limit:
            gate["unlisted_limits"], gate["limits_evidence"] = in_their_words(limit), [limit["id"]]  # the fact stays in Evidence, with its number
            if gate["listing_review"].startswith(gate["unlisted_limits"]):  # one fact, said once, where it matters most
                gate["listing_review"] = ""
    if T["wait_source"] in ("no_review", "not_stated"):  # trying it yourself: with no sourced wait, none was found
        T.update(wait_min_days=None, wait_max_days=None, wait_text="No review found for this stage", wait_source="no_review", wait_note=None)
    if answer == "not_found":
        gate.update(what=NO_GATE, evidence=[])
        L.update(difficulty="Medium", rule="Rated Medium for now, because the review question is still open. See Approval below.")
        L.update(wait_min_days=None, wait_max_days=None, wait_text="Provider doesn't say", wait_source="not_stated",
                 wait_note="See Approval below." + (" A listing review is described, but nothing we read says your users can't connect without it." if gate["listing_review"] else ""))
        if not any("before customers can" in u or "before your users can" in u for u in g["unknowns"]):
            g["unknowns"].insert(0, "What you must pass before your users can connect.")
    elif answer == "no":
        if L["difficulty"] == "Hard":
            L.update(difficulty="Medium", rule="Your users can connect without a review, so this is not Hard.")
        L.update(wait_min_days=None, wait_max_days=None, wait_text="No review needed", wait_source="no_review",
                 wait_note=gate["what"] or None)
        # A quoted fact says users can connect without a review, so the page must not also call that an open question.
        gate["evidence"] = [i for i in gate["evidence"] if real(by[i])]
        g["unknowns"] = [u for u in g["unknowns"] if u != GAP]
        if (g.get("approval_trigger") or {}).get("text") == NO_REVIEW_READ:
            g["approval_trigger"] = {"text": "Nothing before your users connect." + (" A review applies only if you ask for a listing." if gate["listing_review"] else ""),
                                     "evidence": gate["evidence"]}
    elif L["wait_source"] in ("official", "community") and (not wait_holds(L, by) or all(
            about_listing(by[i]) for i in L["evidence"] if i in by and by[i].get("topic") == "review_wait")):
        L.update(wait_min_days=None, wait_max_days=None, wait_text="Provider doesn't say", wait_source="not_stated",
                 wait_note="A review is required, but we found no published time for it.")
    gate["review_before_customers"] = answer
    g["customer_gate"] = gate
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


def run_job(run, query, anyway=False):
    """`anyway`: the person was offered the library guide and asked for fresh research instead."""
    r, t0 = Run(run), time.time()
    try:
        if (re.match(r"https?://", query) or re.fullmatch(r"[\w.-]+\.[a-z]{2,}(/\S*)?", query, re.I)
                or re.fullmatch(r"(localhost|\d{1,3}(\.\d{1,3}){3}|\[[0-9a-f:]+\])(:\d+)?(/\S*)?", query, re.I)):
            try:
                assert_public_url(query if "://" in query else "https://" + query)
            except Blocked as e:
                raise Stop("failed", message=f"We can't open that address: {e}. Try the app's name instead.")
        db.event(run, kind="phase", text="Working out which app this is, then reading its developer docs")
        who = find(r, query, anyway)
        fill(r, who)
        listing, _ = composio_page(r, who["name"])  # if the typed name did not find it, the product's usual name may
        db.event(run, kind="phase", text=f"Pulling out the facts from {sum(bool(t) for t in r.pages.values())} pages")
        claims = extract(r, who)
        for i, c in enumerate(claims, 1):
            c["id"] = f"e{i}"
        db.event(run, kind="phase", text=f"Reopening the cited pages to check {len(claims)} claims")
        check_claims(claims, second_reader)
        n = {k: sum(c["check"].startswith(k) for c in claims) for k in ("found", "not_found", "unreadable")}
        db.event(run, kind="note", text=f"{n['found']} quotes found on their pages, {n['not_found']} not found, "
                                        f"{n['unreadable']} on pages we couldn't read")
        db.event(run, kind="phase", text="Writing your guide from the checked evidence")
        guide, listing = compose(r, who, claims, listing)
        claims = cited(guide, claims)
        slug = f"{slugify(who['name'])}-{secrets.token_hex(3)}"
        body = build(who["name"], who["website"], guide, claims, listing, "live", rules=RULES, model=f"{r.reader} (finding pages), {r.writer} (reading and writing)",
                     light=r.writer in READERS, seconds=round(time.time() - t0), calls=r.calls, tokens=r.tokens, searches=min(r.searches, MAX_SEARCHES))
        db.x("INSERT INTO guides(slug, body, created) VALUES(?,?,?)", slug, json.dumps(body), time.time())
        finish(run, "done", {"slug": slug, "app": who["name"], "rules": RULES})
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
