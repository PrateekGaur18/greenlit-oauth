"""One SQLite file on the host's permanent disk, so guide links survive a restart."""
import json
import os
import sqlite3
import time
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR", "./data"))
DATA.mkdir(parents=True, exist_ok=True)


def con():
    c = sqlite3.connect(DATA / "greenlit.db", timeout=15)
    c.row_factory = sqlite3.Row
    return c


def init():
    with con() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, query TEXT, who TEXT, status TEXT, result TEXT,
          tokens INTEGER DEFAULT 0, calls INTEGER DEFAULT 0, started REAL, finished REAL);
        CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT, at REAL, body TEXT);
        CREATE INDEX IF NOT EXISTS ev ON events(run, n);
        CREATE TABLE IF NOT EXISTS guides(slug TEXT PRIMARY KEY, body TEXT, created REAL);
        """)
        c.execute("UPDATE runs SET status='failed', finished=?, result=? WHERE status='running'",
                  (time.time(), json.dumps({"message": "The server restarted during this run. Please start it again."})))


def q(sql, *a):
    with con() as c:
        return [dict(r) for r in c.execute(sql, a).fetchall()]


def x(sql, *a):
    with con() as c:
        c.execute(sql, a)


def event(run, **body):
    x("INSERT INTO events(run, at, body) VALUES(?,?,?)", run, time.time(), json.dumps(body))
