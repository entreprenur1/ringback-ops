"""SQLite storage layer for RingBack Ops leads, audits, and outbound CRM."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "ringback.db"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open, commit/rollback, and cleanly close a SQLite connection."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Create database tables if they do not already exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS audits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_name TEXT NOT NULL,
                trade TEXT NOT NULL,
                website_url TEXT NOT NULL,
                missed_calls_per_week REAL NOT NULL,
                avg_job_value REAL NOT NULL,
                monthly_leak REAL NOT NULL,
                yearly_leak REAL NOT NULL,
                score INTEGER NOT NULL,
                scan_mode TEXT NOT NULL,
                leaks_json TEXT NOT NULL,
                checks_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_id INTEGER,
                business_name TEXT NOT NULL,
                owner_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT NOT NULL DEFAULT '',
                trade TEXT NOT NULL DEFAULT 'HVAC',
                website_url TEXT NOT NULL DEFAULT '',
                monthly_leak REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'new',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (audit_id) REFERENCES audits(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS prospects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_name TEXT NOT NULL,
                owner_name TEXT NOT NULL DEFAULT '',
                trade TEXT NOT NULL DEFAULT 'HVAC',
                city TEXT NOT NULL DEFAULT '',
                website_url TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'new',
                score INTEGER NOT NULL DEFAULT 0,
                monthly_leak REAL NOT NULL DEFAULT 0,
                audit_summary TEXT NOT NULL DEFAULT '',
                proposal_file TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def save_audit(record: dict[str, Any], db_path: Path | str = DEFAULT_DB_PATH) -> int:
    """Insert an audit result and return its row ID."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO audits (
                business_name, trade, website_url, missed_calls_per_week,
                avg_job_value, monthly_leak, yearly_leak, score, scan_mode,
                leaks_json, checks_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["business_name"],
                record["trade"],
                record.get("website_url", ""),
                float(record["missed_calls_per_week"]),
                float(record["avg_job_value"]),
                float(record["monthly_leak"]),
                float(record["yearly_leak"]),
                int(record["score"]),
                record["scan_mode"],
                json.dumps(record.get("leaks", [])),
                json.dumps(record.get("checks", {})),
                utc_now_iso(),
            ),
        )
        return int(cur.lastrowid)


def save_lead(record: dict[str, Any], db_path: Path | str = DEFAULT_DB_PATH) -> int:
    """Insert a captured lead opt-in and mirror it into the prospects CRM table."""
    init_db(db_path)
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO leads (
                audit_id, business_name, owner_name, email, phone, trade,
                website_url, monthly_leak, status, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("audit_id"),
                record["business_name"],
                record["owner_name"],
                record["email"],
                record.get("phone", ""),
                record.get("trade", "HVAC"),
                record.get("website_url", ""),
                float(record.get("monthly_leak", 0)),
                record.get("status", "new"),
                record.get("notes", ""),
                now,
            ),
        )
        lead_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO prospects (
                business_name, owner_name, trade, city, website_url, email,
                phone, stage, score, monthly_leak, audit_summary, notes,
                updated_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["business_name"],
                record["owner_name"],
                record.get("trade", "HVAC"),
                record.get("city", ""),
                record.get("website_url", ""),
                record["email"],
                record.get("phone", ""),
                "inbound_lead",
                int(record.get("score", 0)),
                float(record.get("monthly_leak", 0)),
                record.get("audit_summary", ""),
                record.get("notes", ""),
                now,
                now,
            ),
        )
        return lead_id


def list_prospects(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return all prospects ordered by most recently updated."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM prospects ORDER BY updated_at DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def list_audits(limit: int = 25, db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return recent website audits."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audits ORDER BY id DESC LIMIT ?", (int(limit),)
        ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["leaks"] = json.loads(item.pop("leaks_json"))
            item["checks"] = json.loads(item.pop("checks_json"))
            out.append(item)
        return out


def upsert_prospect(record: dict[str, Any], db_path: Path | str = DEFAULT_DB_PATH) -> int:
    """Create or update a CRM prospect and return its ID."""
    init_db(db_path)
    now = utc_now_iso()
    prospect_id = record.get("id")
    with get_connection(db_path) as conn:
        if prospect_id:
            allowed_fields = [
                "business_name",
                "owner_name",
                "trade",
                "city",
                "website_url",
                "email",
                "phone",
                "stage",
                "score",
                "monthly_leak",
                "audit_summary",
                "proposal_file",
                "notes",
            ]
            updates = []
            values: list[Any] = []
            for key in allowed_fields:
                if key in record:
                    updates.append(f"{key} = ?")
                    values.append(record[key])
            updates.append("updated_at = ?")
            values.append(now)
            values.append(int(prospect_id))
            conn.execute(
                f"UPDATE prospects SET {', '.join(updates)} WHERE id = ?",
                tuple(values),
            )
            return int(prospect_id)

        cur = conn.execute(
            """
            INSERT INTO prospects (
                business_name, owner_name, trade, city, website_url, email,
                phone, stage, score, monthly_leak, audit_summary,
                proposal_file, notes, updated_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["business_name"],
                record.get("owner_name", ""),
                record.get("trade", "HVAC"),
                record.get("city", ""),
                record.get("website_url", ""),
                record.get("email", ""),
                record.get("phone", ""),
                record.get("stage", "new"),
                int(record.get("score", 0)),
                float(record.get("monthly_leak", 0)),
                record.get("audit_summary", ""),
                record.get("proposal_file", ""),
                record.get("notes", ""),
                now,
                now,
            ),
        )
        return int(cur.lastrowid)


def get_prospect(prospect_id: int, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Fetch a single prospect by ID."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM prospects WHERE id = ?", (int(prospect_id),)).fetchone()
        return dict(row) if row else None
