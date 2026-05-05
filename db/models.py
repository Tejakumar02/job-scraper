"""
db/models.py — SQLite schema and manager.
Zero external dependencies beyond the stdlib.
"""
from __future__ import annotations
import sqlite3
import os
import json
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional

from config import config

logger = logging.getLogger(__name__)


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url         TEXT UNIQUE NOT NULL,
    title       TEXT,
    company     TEXT,
    score       REAL,
    decision    TEXT CHECK(decision IN ('APPLY','SKIP','MAYBE','REVIEW','APPLIED')),
    reason      TEXT,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS resumes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      INTEGER REFERENCES jobs(id),
    resume_text TEXT,
    resume_html TEXT,
    pdf_path    TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS cover_letters (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      INTEGER REFERENCES jobs(id),
    subject     TEXT,
    body        TEXT,
    pdf_path    TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);
"""


class DatabaseManager:
    def __init__(self):
        db_path = config.database.path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        logger.info(f"[DB] Connected to {db_path}")

    # ── Jobs ──────────────────────────────────────────────────────────────────

    def save_job(self, data: Dict[str, Any]) -> int:
        """Upsert job record. Returns job ID."""
        cur = self.conn.execute(
            """INSERT INTO jobs (url, title, company, score, decision, reason)
               VALUES (:url, :title, :company, :score, :decision, :reason)
               ON CONFLICT(url) DO UPDATE SET
                 title=excluded.title, company=excluded.company,
                 score=excluded.score, decision=excluded.decision,
                 reason=excluded.reason, updated_at=datetime('now')
               RETURNING id""",
            {
                "url": data.get("url", ""),
                "title": data.get("title", ""),
                "company": data.get("company", ""),
                "score": data.get("score", 0.0),
                "decision": data.get("decision", "SKIP"),
                "reason": data.get("reason", ""),
            },
        )
        job_id = cur.fetchone()[0]
        self.conn.commit()
        return job_id

    def update_job_status(self, job_id: int, status: str):
        self.conn.execute(
            "UPDATE jobs SET decision=?, updated_at=datetime('now') WHERE id=?",
            (status, job_id)
        )
        self.conn.commit()

    def get_all_jobs(self, limit: int = 100) -> List[Dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_jobs_by_decision(self, decision: str) -> List[Dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE decision=? ORDER BY score DESC", (decision,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Resumes ───────────────────────────────────────────────────────────────

    def save_resume(self, job_id: int, text: str, html: str, pdf_path: Optional[str] = None):
        self.conn.execute(
            "INSERT INTO resumes (job_id, resume_text, resume_html, pdf_path) VALUES (?,?,?,?)",
            (job_id, text, html, pdf_path)
        )
        self.conn.commit()

    def get_resume_for_job(self, job_id: int) -> Optional[Dict]:
        row = self.conn.execute(
            "SELECT * FROM resumes WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)
        ).fetchone()
        return dict(row) if row else None

    # ── Cover Letters ─────────────────────────────────────────────────────────

    def save_cover_letter(self, job_id: int, subject: str, body: str):
        self.conn.execute(
            "INSERT INTO cover_letters (job_id, subject, body) VALUES (?,?,?)",
            (job_id, subject, body)
        )
        self.conn.commit()

    def get_cover_letter_for_job(self, job_id: int) -> Optional[Dict]:
        row = self.conn.execute(
            "SELECT * FROM cover_letters WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)
        ).fetchone()
        return dict(row) if row else None
