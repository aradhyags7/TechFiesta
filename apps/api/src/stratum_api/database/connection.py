"""SQLite connection management and SQL migration runner."""

from __future__ import annotations

import datetime as dt
import pathlib
import sqlite3

DEFAULT_MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parents[3] / "migrations"


def connect(db_path: str | pathlib.Path = ":memory:") -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and safe concurrency settings."""
    path_str = str(db_path)
    conn = sqlite3.connect(path_str)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path_str != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def apply_migrations(
    conn: sqlite3.Connection,
    migrations_dir: pathlib.Path = DEFAULT_MIGRATIONS_DIR,
) -> list[str]:
    """Apply pending ``*.sql`` migrations in lexical order."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied = {
        row["version"]
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    newly_applied: list[str] = []
    for sql_file in sorted(migrations_dir.glob("*.sql")):
        version = sql_file.stem
        if version in applied:
            continue
        script = sql_file.read_text(encoding="utf-8")
        with conn:
            conn.executescript(script)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
            )
        newly_applied.append(version)
    return newly_applied
