"""
commodities_feed.py — TradingEconomics commodities cache.

The data source is tradingeconomics.com/commodities, scraped by
NewsNowCrawler.crawl_commodities (see crawler.py). This module is just the
cache/access layer: it stores the scraped board in SQLite with a TTL, serves it
back fast, and keeps the last good copy as a fallback if a scrape fails.

app.py injects the scrape function via set_fetcher() so this stays decoupled
from the crawler/event-loop.

    set_fetcher(fn)         fn() -> dict {groups, updated, ...}  (raises on error)
    get_commodities()       -> dict for the /api/commodities route
"""

import json
import logging
import sqlite3
import time
from pathlib import Path

log = logging.getLogger("commodities")

DB_PATH     = Path(__file__).parent / "headlines.db"   # reuse the existing DB file
TTL_SECONDS = 10 * 60                                   # rescrape at most every 10 min
KEY         = "board"

_FETCHER = None   # set by app.py -> fn() -> dict


def set_fetcher(fn):
    global _FETCHER
    _FETCHER = fn


def _conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init_commodities_db():
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS commodities_cache (
                key         TEXT PRIMARY KEY,
                data        TEXT NOT NULL,
                fetched_at  REAL NOT NULL
            )
        """)
        c.commit()
    log.info("Commodities cache table ready at %s", DB_PATH)


def _read_cache():
    with _conn() as c:
        row = c.execute(
            "SELECT data, fetched_at FROM commodities_cache WHERE key = ?", (KEY,)
        ).fetchone()
    if not row:
        return None, 0.0
    return json.loads(row["data"]), row["fetched_at"]


def _write_cache(payload):
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO commodities_cache (key, data, fetched_at) VALUES (?,?,?)",
            (KEY, json.dumps(payload), time.time()),
        )
        c.commit()


def get_commodities(force=False):
    """
    Return {groups, updated, fetched_at, age_s, stale, from_cache[, error]}.
    Rescrapes only when the cache is older than TTL. On scrape failure it serves
    the last good cached copy (marked stale) so the panel never goes blank.
    """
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
        return {"groups": [], "updated": "", "fetched_at": None, "age_s": None,
                "stale": True, "from_cache": False, "error": "scraper not configured"}

    try:
        payload = _FETCHER()
        if payload.get("error"):
            raise RuntimeError(payload["error"])
        if not payload.get("groups"):
            raise RuntimeError("no commodity groups parsed")
        store = {"groups": payload["groups"], "updated": payload.get("updated", "")}
        _write_cache(store)
        log.info("Commodities scraped: %d groups, %d items",
                 len(store["groups"]), sum(len(g["items"]) for g in store["groups"]))
        return {**store, "fetched_at": time.time(), "age_s": 0,
                "stale": False, "from_cache": False}
    except Exception as e:
        log.warning("Commodities scrape failed; serving cache. %s", e)
        if cached is not None:
            return {**cached, "fetched_at": fetched_at,
                    "age_s": int(age) if age is not None else None,
                    "stale": True, "from_cache": True, "error": str(e)}
        return {"groups": [], "updated": "", "fetched_at": None, "age_s": None,
                "stale": True, "from_cache": False, "error": str(e)}
