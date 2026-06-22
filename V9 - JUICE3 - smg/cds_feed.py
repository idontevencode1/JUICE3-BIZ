"""
cds_feed.py — Sovereign CDS cache (World Government Bonds).

Source: worldgovernmentbonds.com/sovereign-cds, scraped (JS-rendered) by
NewsNowCrawler.crawl_cds. This is the cache/access layer: stores the scraped
board in SQLite with a TTL, serves it back fast, keeps the last good copy as a
fallback if a scrape fails. app.py injects the scrape fn via set_fetcher().

    set_fetcher(fn)     fn() -> dict {items, updated, ...}  (raises on error)
    get_cds()           -> dict for the /api/cds route
"""

import json
import logging
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("cds")

DB_PATH     = Path(__file__).parent / "headlines.db"
TTL_SECONDS = 30 * 60                                   # rescrape at most every 30 min
KEY         = "board"

_FETCHER = None


def set_fetcher(fn):
    global _FETCHER
    _FETCHER = fn


def _conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_cds_db():
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS cds_cache (
                key         TEXT PRIMARY KEY,
                data        TEXT NOT NULL,
                fetched_at  REAL NOT NULL
            )
        """)
        c.commit()
    log.info("CDS cache table ready at %s", DB_PATH)


def _read_cache():
    with _conn() as c:
        row = c.execute("SELECT data, fetched_at FROM cds_cache WHERE key = ?", (KEY,)).fetchone()
    if not row:
        return None, 0.0
    return json.loads(row["data"]), row["fetched_at"]


def _write_cache(payload):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO cds_cache (key, data, fetched_at) VALUES (?,?,?)",
                  (KEY, json.dumps(payload), time.time()))
        c.commit()


def get_cds(force=False):
    """Return {items, updated, fetched_at, age_s, stale, from_cache[, error]}."""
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
        return {"items": [], "updated": "", "fetched_at": None, "age_s": None,
                "stale": True, "from_cache": False, "error": "scraper not configured"}

    try:
        payload = _FETCHER()
        if payload.get("error"):
            raise RuntimeError(payload["error"])
        if not payload.get("items"):
            raise RuntimeError("no CDS rows parsed")
        store = {"items": payload["items"], "updated": payload.get("updated", "")}
        _write_cache(store)
        log.info("CDS scraped: %d sovereigns", len(store["items"]))
        return {**store, "fetched_at": time.time(), "age_s": 0,
                "stale": False, "from_cache": False}
    except Exception as e:
        log.warning("CDS scrape failed; serving cache. %s", e)
        if cached is not None:
            return {**cached, "fetched_at": fetched_at,
                    "age_s": int(age) if age is not None else None,
                    "stale": True, "from_cache": True, "error": str(e)}
        return {"items": [], "updated": "", "fetched_at": None, "age_s": None,
                "stale": True, "from_cache": False, "error": str(e)}
