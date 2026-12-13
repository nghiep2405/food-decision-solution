from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = BACKEND_ROOT / "data"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
MIGRATIONS_PATH = Path(__file__).with_name("migrations")
DEFAULT_DATABASE_PATH = DATA_ROOT / "food_decision.db"


def resolve_database_path(database_path: str | Path | None = None) -> Path:
    if database_path is not None:
        return Path(database_path).resolve()

    configured_path = os.getenv("FOOD_DECISION_DB_PATH")
    if configured_path:
        return Path(configured_path).resolve()
    return DEFAULT_DATABASE_PATH


def _apply_safe_migrations(connection: sqlite3.Connection) -> None:
    """Apply idempotent schema migrations on existing SQLite databases."""

    tables = {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    if "decision_runs" in tables:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(decision_runs)").fetchall()
        }
        if "weight_version" not in columns:
            connection.execute("ALTER TABLE decision_runs ADD COLUMN weight_version TEXT")

    if "request_parse_runs" not in tables and "decision_runs" in tables:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS request_parse_runs (
                id TEXT PRIMARY KEY,
                original_text TEXT NOT NULL,
                parsed_mode TEXT CHECK (parsed_mode IS NULL OR parsed_mode IN ('direct', 'recommendation')),
                draft_json TEXT NOT NULL,
                extracted_fields_json TEXT NOT NULL DEFAULT '[]',
                missing_fields_json TEXT NOT NULL DEFAULT '[]',
                clarification_questions_json TEXT NOT NULL DEFAULT '[]',
                confidence REAL CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
                parse_status TEXT NOT NULL CHECK (
                    parse_status IN ('ready', 'needs_clarification', 'fallback')
                ),
                used_agent INTEGER NOT NULL DEFAULT 0 CHECK (used_agent IN (0, 1)),
                model_version TEXT,
                prompt_version TEXT,
                latency_ms INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0),
                created_at TEXT NOT NULL
            )
            """
        )


def connect_database(database_path: str | Path | None = None) -> sqlite3.Connection:
    path = resolve_database_path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    _apply_safe_migrations(connection)
    tables = {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    if {"decision_runs", "feedback_submissions"}.issubset(tables):
        _apply_migrations(connection)
    return connection



def initialize_database(
    database_path: str | Path | None = None,
    *,
    reset: bool = False,
) -> Path:
    path = resolve_database_path(database_path)
    if reset and path.exists():
        path.unlink()

    with closing(connect_database(path)) as connection:
        with connection:
            connection.executescript(
                SCHEMA_PATH.read_text(encoding="utf-8")
            )
            _apply_safe_migrations(connection)
            _apply_migrations(connection)

    return path



def _apply_migrations(connection: sqlite3.Connection) -> None:
    """Apply versioned, append-only schema changes to existing databases."""

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.commit()
    if not MIGRATIONS_PATH.exists():
        return

    applied = {
        row["version"]
        for row in connection.execute("SELECT version FROM schema_migrations")
    }
    for migration in sorted(MIGRATIONS_PATH.glob("*.sql")):
        if migration.name in applied:
            continue
        version = migration.name.replace("'", "''")
        script = migration.read_text(encoding="utf-8")
        try:
            connection.executescript(
                "BEGIN IMMEDIATE;\n"
                f"{script}\n"
                "INSERT INTO schema_migrations(version) "
                f"VALUES ('{version}');\n"
                "COMMIT;"
            )
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
