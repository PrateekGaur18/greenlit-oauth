"""Says which free Gemini models can answer right now. Run it on the morning of a demo.

    set -a; . ./.env; set +a; uv run python -m scripts.check_allowance

It sends one tiny question to each model, so each line costs one request from that model's daily allowance
(20 a day on the stronger ones). The key is read from the environment and never printed.
"""
from app import agent, llm


def check(models=None):
    out = []
    for m in models or agent.WRITERS + agent.READERS:
        try:
            llm.gemini(m, "Reply with the single word: ok", [agent.said("ok?")], timeout=30)
            out.append((m, "ready", ""))
        except llm.Unavailable as e:
            state = "used up for today" if e.today else {"limit": "busy right now, try again in a minute", "auth": "key missing or refused",
                                                         "down": "service not answering"}.get(e.kind, "refused the request")
            out.append((m, state, ""))
    return out


if __name__ == "__main__":
    rows = check()
    for m, state, _ in rows:
        print(f"{'stronger' if m in agent.WRITERS else 'lighter ':9} {m:24} {state}")
    strong = [m for m, s, _ in rows if m in agent.WRITERS and s == "ready"]
    print("\nA stronger model will write the guides." if strong else
          "\nNo stronger model is ready, so a lighter one would write. Guides will say so at the top. Their daily allowance resets about once a day.")
