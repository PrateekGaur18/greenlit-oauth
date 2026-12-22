"""Thin clients for the two free services: Gemini (the model) and Tavily (search, and reading pages built by scripts)."""
import os
import random
import re
import time

import httpx

GEMINI = "https://generativelanguage.googleapis.com/v1beta/interactions"
TAVILY = "https://api.tavily.com"


class Unavailable(Exception):
    """The service can't answer. `kind`: limit (free quota used up), auth (key missing or refused), down, or bad."""

    def __init__(self, kind, detail=""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind


def _post(url, headers, body, timeout, tries=3):
    err = Unavailable("down")
    waited = False
    for n in range(tries):
        if n and not waited:
            time.sleep(2 ** (n + 1) + random.random())
        try:
            r = httpx.post(url, headers=headers, json=body, timeout=timeout)
        except httpx.HTTPError as e:
            err = Unavailable("down", type(e).__name__)
            continue
        if r.status_code < 300:
            return r.json()
        # Bodies can echo the request, never the key (it is only in a header).
        kind = ("limit" if r.status_code in (429, 432, 433) else "down" if r.status_code in (408, 500, 502, 503, 504)
                else "auth" if r.status_code in (401, 403) else "bad")
        err = Unavailable(kind, f"{r.status_code} {r.text[:600]}")
        if kind == "limit" and url == GEMINI:
            if re.search(r"per.?day", r.text, re.I) or waited:
                break  # today's allowance is gone: let the next model try
            m = re.search(r"retry(?:Delay\W+| in )(\d+)", r.text)
            waited = True
            time.sleep(min(int(m[1]) + 1 if m else 20, 45))  # only this minute's allowance is gone
            continue
        if kind in ("auth", "bad") or r.status_code in (432, 433):
            break
    raise err


def gemini(model, system, history, tools=None, schema=None, thinking="low", timeout=150):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise Unavailable("auth", "no Gemini key")
    body = {"model": model, "store": False, "system_instruction": system, "input": history,
            "generation_config": {"thinking_level": thinking}}
    if tools:
        body["tools"] = tools
    if schema:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    return _post(GEMINI, {"x-goog-api-key": key}, body, timeout)


def text_of(reply):
    out = [c.get("text", "") for s in reply.get("steps", []) if s.get("type") == "model_output" for c in s.get("content", [])]
    return "".join(out)


def _tavily(path, body):
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        raise Unavailable("auth", "no Tavily key")
    return _post(f"{TAVILY}/{path}", {"Authorization": f"Bearer {key}"}, body, 30, tries=2)


def search(query):
    r = _tavily("search", {"query": query[:380], "search_depth": "basic", "max_results": 6})
    return [{"title": i.get("title"), "url": i.get("url"), "snippet": (i.get("content") or "")[:500]} for i in r.get("results", [])]


def extract(url):
    """Page text read by Tavily's reader. Only for public pages our own reader found empty."""
    r = _tavily("extract", {"urls": [url], "format": "text"})
    return next((i.get("raw_content") or "" for i in r.get("results", [])), "")
