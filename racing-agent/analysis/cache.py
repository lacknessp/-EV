"""
SQLite cache for Claude API responses.

Keyed on (race_id, rubric_version) so that:
- Re-runs of the backtest use cached responses (no API cost).
- A rubric version change forces fresh API calls for all races.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent.parent / "data" / "cache.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_cache (
            race_id        TEXT NOT NULL,
            rubric_version TEXT NOT NULL,
            cached_at      TEXT NOT NULL,
            response_json  TEXT NOT NULL,
            PRIMARY KEY (race_id, rubric_version)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS race_store (
            race_id    TEXT PRIMARY KEY,
            scraped_at TEXT NOT NULL,
            race_json  TEXT NOT NULL
        )
        """
    )
    conn.commit()


def get_cached_analysis(race_id: str, rubric_version: str) -> Optional[dict]:
    """Returns cached analysis dict if it exists, else None."""
    with _connect() as conn:
        _init_db(conn)
        row = conn.execute(
            "SELECT response_json FROM analysis_cache WHERE race_id=? AND rubric_version=?",
            (race_id, rubric_version),
        ).fetchone()
    if row:
        return json.loads(row["response_json"])
    return None


def save_analysis(race_id: str, rubric_version: str, response: dict) -> None:
    """Saves an analysis response to the cache."""
    with _connect() as conn:
        _init_db(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO analysis_cache (race_id, rubric_version, cached_at, response_json)
            VALUES (?, ?, ?, ?)
            """,
            (race_id, rubric_version, datetime.utcnow().isoformat(), json.dumps(response)),
        )
        conn.commit()


def save_race(race_id: str, race_card_json: str, scraped_at: Optional[str] = None) -> None:
    """Persists a scraped RaceCard JSON to the race store."""
    with _connect() as conn:
        _init_db(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO race_store (race_id, scraped_at, race_json)
            VALUES (?, ?, ?)
            """,
            (race_id, scraped_at or datetime.utcnow().isoformat(), race_card_json),
        )
        conn.commit()


def load_race(race_id: str) -> Optional[dict]:
    """Loads a race card dict from the store."""
    with _connect() as conn:
        _init_db(conn)
        row = conn.execute(
            "SELECT race_json FROM race_store WHERE race_id=?",
            (race_id,),
        ).fetchone()
    if row:
        return json.loads(row["race_json"])
    return None


def list_cached_race_ids() -> list[str]:
    """Returns all race IDs in the store."""
    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute("SELECT race_id FROM race_store ORDER BY scraped_at").fetchall()
    return [r["race_id"] for r in rows]


def list_uncached_race_ids(rubric_version: str) -> list[str]:
    """Returns race IDs that do NOT yet have a cached analysis for the given rubric version."""
    with _connect() as conn:
        _init_db(conn)
        rows = conn.execute(
            """
            SELECT rs.race_id FROM race_store rs
            LEFT JOIN analysis_cache ac
              ON rs.race_id = ac.race_id AND ac.rubric_version = ?
            WHERE ac.race_id IS NULL
            ORDER BY rs.scraped_at
            """,
            (rubric_version,),
        ).fetchall()
    return [r["race_id"] for r in rows]


def cache_stats(rubric_version: str) -> dict:
    """Returns a summary of cache coverage for a given rubric version."""
    with _connect() as conn:
        _init_db(conn)
        total = conn.execute("SELECT COUNT(*) FROM race_store").fetchone()[0]
        cached = conn.execute(
            "SELECT COUNT(*) FROM analysis_cache WHERE rubric_version=?",
            (rubric_version,),
        ).fetchone()[0]
    return {"total_races": total, "cached_analyses": cached, "missing": total - cached}
