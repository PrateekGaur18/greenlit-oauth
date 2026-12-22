"""Saves the key you just copied into .env and tests it. Works for both keys. Never prints a key. macOS only."""
import re
import subprocess
from pathlib import Path

import httpx

root = Path(__file__).parent.parent
env = root / ".env"
key = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
# Only text that looks like one of the two keys is ever sent anywhere.
if re.fullmatch(r"tvly-[A-Za-z0-9_-]{10,}", key):
    name, var, url, head = "Tavily", "TAVILY_API_KEY", "https://api.tavily.com/usage", {"Authorization": f"Bearer {key}"}
elif re.fullmatch(r"AIza[A-Za-z0-9_-]{30,}|AQ\.[A-Za-z0-9_.-]{20,}", key):
    name, var, url, head = "Gemini", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/models/gemini-helium", {"x-goog-api-key": key}
else:
    raise SystemExit("\nNo key found. Press the Copy button next to your Gemini or Tavily key, then run this again.\n")
try:
    r = httpx.get(url, headers=head, timeout=20)
except httpx.HTTPError:
    raise SystemExit(f"\nCouldn't reach {name}. Check your internet connection and run this again.\n")
if r.status_code >= 400:
    raise SystemExit(f"\n{name} refused this key (error {r.status_code}). If it's brand new, wait a minute and run this again.\n")
text = env.read_text() if env.exists() else ""
if f"{var}=" not in text:
    text = (root / ".env.example").read_text()
text = re.sub(rf"(?m)^{var}=.*$", lambda m: f"{var}={key}", text)
env.touch(mode=0o600)
env.chmod(0o600)
env.write_text(text)
subprocess.run(["pbcopy"], input="", text=True)
left = [n for n, v in (("Gemini", "GEMINI_API_KEY"), ("Tavily", "TAVILY_API_KEY")) if not re.search(rf"(?m)^{v}=\S+", text)]
print(f"\nDone. Your {name} key is saved and it works.")
print(f"Now copy your {left[0]} key and run this again.\n" if left else "Both keys are in. Go back to Claude and say: keys saved\n")
