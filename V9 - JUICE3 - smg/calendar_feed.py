"""
calendar_feed.py — Economic calendar cache (TradingEconomics).

Source: tradingeconomics.com/calendar, scraped by NewsNowCrawler.crawl_calendar.
Cache/access layer: stores the day-grouped events in SQLite with a TTL, serves
them back fast, keeps the last good copy as a fallback if a scrape fails.
app.py injects the scrape fn via set_fetcher().

    set_fetcher(fn)     fn() -> dict {days, ...}  (raises on error)
    get_calendar()      -> dict for the /api/calendar route
"""

import json
import logging
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("calendar")

DB_PATH     = Path(__file__).parent / "headlines.db"
TTL_SECONDS = 15 * 60                                   # rescrape at most every 15 min
KEY         = "board"

_FETCHER = None


def set_fetcher(fn):
    global _FETCHER
    _FETCHER = fn


def _conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_calendar_db():
    with _conn() as c:
        # A previous (abandoned) calendar version left a differently-shaped
        # calendar_cache table in this DB. CREATE TABLE IF NOT EXISTS won't fix a
        # stale schema, so drop it if it lacks our columns, then (re)create.
        cols = [r[1] for r in c.execute("PRAGMA table_info(calendar_cache)").fetchall()]
        if cols and not {"key", "data", "fetched_at"}.issubset(set(cols)):
            log.info("Migrating stale calendar_cache schema (had columns: %s)", cols)
            c.execute("DROP TABLE calendar_cache")
        c.execute("""
            CREATE TABLE IF NOT EXISTS calendar_cache (
                key         TEXT PRIMARY KEY,
                data        TEXT NOT NULL,
                fetched_at  REAL NOT NULL
            )
        """)
        c.commit()
    log.info("Calendar cache table ready at %s", DB_PATH)


def _read_cache():
    with _conn() as c:
        row = c.execute("SELECT data, fetched_at FROM calendar_cache WHERE key = ?", (KEY,)).fetchone()
    if not row:
        return None, 0.0
    return json.loads(row["data"]), row["fetched_at"]


def _write_cache(payload):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO calendar_cache (key, data, fetched_at) VALUES (?,?,?)",
                  (KEY, json.dumps(payload), time.time()))
        c.commit()


def get_calendar(force=False):
    """Return {days, fetched_at, age_s, stale, from_cache[, error]}."""
    cached, fetched_at = _read_cache()
    age = (time.time() - fetched_at) if fetched_at else None

    if cached is not None and not force and age is not None and age < TTL_SECONDS:
        return {**cached, "fetched_at": fetched_at, "age_s": int(age),
                "stale": False, "from_cache": True}

    if _FETCHER is None:
        if cached is not None:
            return {**cached, "fetched_at": fetched_at,
                    "age_s": int(age) if age is not None else None,
                    "stale": True, "from_cache": True, "error": "scraper not configured"}
        return {"days": [], "fetched_at": None, "age_s": None,
                "stale": True, "from_cache": False, "error": "scraper not configured"}

    try:
        payload = _FETCHER()
        if payload.get("error"):
            raise RuntimeError(payload["error"])
        if not payload.get("days"):
            raise RuntimeError("no calendar events parsed")
        store = {"days": payload["days"]}
        _write_cache(store)
        log.info("Calendar scraped: %d events across %d days",
                 sum(len(d["events"]) for d in store["days"]), len(store["days"]))
        return {**store, "fetched_at": time.time(), "age_s": 0,
                "stale": False, "from_cache": False}
    except Exception as e:
        log.warning("Calendar scrape failed; serving cache. %s", e)
        if cached is not None:
            return {**cached, "fetched_at": fetched_at,
                    "age_s": int(age) if age is not None else None,
                    "stale": True, "from_cache": True, "error": str(e)}
        return {"days": [], "fetched_at": None, "age_s": None,
                "stale": True, "from_cache": False, "error": str(e)}
