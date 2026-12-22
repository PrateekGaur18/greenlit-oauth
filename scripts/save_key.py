"""Saves the Anthropic key you just copied into .env and tests it. Never prints the key. macOS only."""
import re
import subprocess
from pathlib import Path

env = Path(__file__).parent.parent / ".env"
key = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
if not re.fullmatch(r"sk-ant-[A-Za-z0-9_-]{20,}", key):
    raise SystemExit("\nNo key found. Press the Copy button next to your new key in the Claude Console, then run this again.\n")

import anthropic  # noqa: E402

try:
    anthropic.Anthropic(api_key=key).models.retrieve("claude-opus-5-6")
except anthropic.APIStatusError as e:
    raise SystemExit(f"\nThe key was copied, but Anthropic refused it (error {e.status_code}). Create a new key and try again.\n")
except anthropic.APIConnectionError:
    raise SystemExit("\nCouldn't reach Anthropic. Check your internet connection and run this again.\n")
text = env.read_text() if env.exists() else (env.parent / ".env.example").read_text()
text = re.sub(r"(?m)^ANTHROPIC_API_KEY=.*$", "ANTHROPIC_API_KEY=" + key, text)
env.touch(mode=0o600)
env.chmod(0o600)
env.write_text(text)
subprocess.run(["pbcopy"], input="", text=True)
print("\nDone. Your key is saved and it works. Go back to Claude and say: key saved\n")
