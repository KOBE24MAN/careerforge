from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("CAREERFORGE_DB_PATH", BASE_DIR / "data" / "careerforge.db"))


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def initialize_database() -> None:
    with connection() as conn:
        conn.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS applications (
                id TEXT PRIMARY KEY,
                candidate_name TEXT NOT NULL,
                company TEXT NOT NULL,
                role_title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'generated',
                match_score INTEGER NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_applications_company_status
                ON applications(company, status);

            CREATE TABLE IF NOT EXISTS artifacts (
                id TEXT PRIMARY KEY,
                application_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                relative_path TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(application_id) REFERENCES applications(id)
            );
            CREATE INDEX IF NOT EXISTS idx_artifacts_application
                ON artifacts(application_id);
            PRAGMA optimize;
            """
        )


def save_application(
    application_id: str,
    candidate_name: str,
    company: str,
    role_title: str,
    match_score: int,
    result: dict,
) -> None:
    safe_result = dict(result)
    safe_result.pop("provider", None)
    with connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO applications
                (id, candidate_name, company, role_title, match_score, result_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                application_id,
                candidate_name,
                company,
                role_title,
                int(match_score),
                json.dumps(safe_result, ensure_ascii=False),
            ),
        )


def save_artifact(artifact_id: str, application_id: str, kind: str, relative_path: str) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO artifacts(id, application_id, kind, relative_path) VALUES (?, ?, ?, ?)",
            (artifact_id, application_id, kind, relative_path),
        )
