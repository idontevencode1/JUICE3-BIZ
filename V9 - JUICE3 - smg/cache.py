"""
cache.py — SQLite-backed headline cache with TTL.

Every crawl result is stored as JSON keyed by country name.
Entries expire after TTL_MINUTES and are re-crawled transparently.
A background thread warms the full country list on a schedule.
"""

import json
import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

log = logging.getLogger("cache")

DB_PATH     = Path(__file__).parent / "headlines.db"
TTL_MINUTES = 30
TTL_SECONDS = TTL_MINUTES * 60


# ── DB setup ──────────────────────────────────────────────────────────────────

def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS headlines (
                country     TEXT PRIMARY KEY,
                data        TEXT NOT NULL,
                cached_at   REAL NOT NULL
            )
        """)
        conn.commit()
    log.info("Cache DB ready at %s", DB_PATH)


# ── Read / write ──────────────────────────────────────────────────────────────

def get_cached(country: str) -> Optional[dict]:
    """Return cached result if fresh, else None."""
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT data, cached_at FROM headlines WHERE country = ?", (country,)
        ).fetchone()
    if not row:
        return None
    age = time.time() - row["cached_at"]
    if age > TTL_SECONDS:
        log.debug("Cache STALE for %s (%.0fs old)", country, age)
        return None
    log.debug("Cache HIT for %s (%.0fs old)", country, age)
    result = json.loads(row["data"])
    result["from_cache"] = True
    result["cache_age_s"] = int(age)
    return result


def set_cached(country: str, data: dict):
    """Store a crawl result."""
    with _get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO headlines (country, data, cached_at) VALUES (?, ?, ?)",
            (country, json.dumps(data), time.time())
        )
        conn.commit()
    log.debug("Cache SET for %s", country)


def get_all_cached() -> dict:
    """Return all fresh cache entries as {country: data}."""
    cutoff = time.time() - TTL_SECONDS
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT country, data, cached_at FROM headlines WHERE cached_at > ?", (cutoff,)
        ).fetchall()
    return {
        row["country"]: {**json.loads(row["data"]), "cache_age_s": int(time.time() - row["cached_at"])}
        for row in rows
    }


def cache_stats() -> dict:
    """How many countries are cached and how fresh they are."""
    cutoff = time.time() - TTL_SECONDS
    with _get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM headlines").fetchone()[0]
        fresh = conn.execute(
            "SELECT COUNT(*) FROM headlines WHERE cached_at > ?", (cutoff,)
        ).fetchone()[0]
        oldest = conn.execute(
            "SELECT MIN(cached_at) FROM headlines WHERE cached_at > ?", (cutoff,)
        ).fetchone()[0]
    return {
        "total_stored": total,
        "fresh":        fresh,
        "stale":        total - fresh,
        "oldest_fresh": datetime.fromtimestamp(oldest, tz=timezone.utc).isoformat() if oldest else None,
        "ttl_minutes":  TTL_MINUTES,
    }


# ── Background warmer ─────────────────────────────────────────────────────────

class CacheWarmer:
    """
    Crawls all countries in the background on a schedule.
    Staggers requests with a small delay to be polite to NewsNow.
    """

    def __init__(self, crawler_factory, countries: list,
                 interval_minutes: int = TTL_MINUTES,
                 delay_between_s: float = 3.0):
        self._factory        = crawler_factory   # callable → NewsNowCrawler
        self._countries      = countries
        self._interval       = interval_minutes * 60
        self._delay          = delay_between_s
        self._thread: Optional[threading.Thread] = None
        self._stop           = threading.Event()

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name="cache-warmer")
        self._thread.start()
        log.info("Cache warmer started — %d countries, every %d min, %.1fs delay",
                 len(self._countries), self._interval // 60, self._delay)

    def stop(self):
        self._stop.set()

    def _run(self):
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        # Start the crawler once and reuse it
        crawler = self._factory()
        loop.run_until_complete(crawler.start())

        try:
            while not self._stop.is_set():
                log.info("Cache warm cycle starting (%d countries)…", len(self._countries))
                start = time.time()

                for country in self._countries:
                    if self._stop.is_set():
                        break

                    # Skip if still fresh
                    cached = get_cached(country)
                    if cached:
                        log.debug("Warmer skipping %s (still fresh)", country)
                        continue

                    try:
                        result = loop.run_until_complete(
                            crawler.crawl_country(country, max_headlines=25)
                        )
                        if not result.get("error"):
                            set_cached(country, result)
                            log.info("Warmed: %-35s  %2d headlines", country, result.get("count", 0))
                        else:
                            log.warning("Warmer error for %s: %s", country, result["error"][:80])
                    except Exception as e:
                        log.warning("Warmer exception for %s: %s", country, e)

                    # Polite delay between requests
                    self._stop.wait(self._delay)

                elapsed = time.time() - start
                log.info("Cache warm cycle done in %.0fs. Sleeping %ds.", elapsed, self._interval)

                # Sleep until next cycle (check stop every 10s)
                deadline = time.time() + self._interval
                while time.time() < deadline and not self._stop.is_set():
                    self._stop.wait(10)

        finally:
            loop.run_until_complete(crawler.close())
            loop.close()
            log.info("Cache warmer stopped.")
