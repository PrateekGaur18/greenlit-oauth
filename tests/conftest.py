import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()  # before the app is imported, so tests never touch real data
for k in ("GEMINI_API_KEY", "TAVILY_API_KEY"):
    os.environ.pop(k, None)
