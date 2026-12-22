"""Append-only SQLite event store enforcing H-002 envelope and generation rules."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from typing import Any

from stratum_api.database.errors import ConflictError, DuplicateRecordError

ALLOWED_EVENT_TYPES = frozenset(
    {
        "transactions.ingested",
        "networks.candidate",
        "analysis.completed",
        "investigations.created",
    }
)


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_envelope(envelope: dict[str, Any]) -> None:
    required = {
        "schema_version",
        "event_id",
        "event_type",
        "generation",
        "subject",
        "occurred_at",
        "run_id",
        "payload",
    }
    if set(envelope.keys()) != required:
        raise ValueError(f"Envelope must contain exact keys {sorted(required)}")
    if envelope["schema_version"] != "1.0.0":
        raise ValueError("schema_version must be '1.0.0'")
    if envelope["event_type"] not in ALLOWED_EVENT_TYPES:
        raise ValueError(f"Invalid event_type: {envelope['event_type']!r}")
    gen = envelope["generation"]
    if not isinstance(gen, int) or isinstance(gen, bool) or gen < 1:
        raise ValueError("generation must be an integer >= 1")
    for field in ("event_id", "subject", "run_id", "occurred_at"):
        val = envelope[field]
        if not isinstance(val, str) or not val:
            raise ValueError(f"{field} must be a non-empty string")
    if not envelope["occurred_at"].endswith("Z"):
        raise ValueError("occurred_at must be a UTC timestamp ending in 'Z'")
    if not isinstance(envelope["payload"], dict):
        raise ValueError("payload must be a JSON object")


class EventStore:
    """Shared persistent event log readable by API SSE and writable by worker."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create_generation(self, *, run_id: str | None = None) -> int:
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO event_generations (run_id, created_at) VALUES (?, ?)",
                (run_id, _utc_now()),
            )
            return int(cur.lastrowid)

    def append(self, envelope: dict[str, Any]) -> int:
        validate_envelope(envelope)
        payload_json = json.dumps(envelope["payload"], sort_keys=True, separators=(",", ":"))
        with self._conn:
            try:
                cur = self._conn.execute(
                    """
                    INSERT INTO event_log
                        (event_id, schema_version, event_type, generation,
                         subject, occurred_at, run_id, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        envelope["event_id"],
                        envelope["schema_version"],
                        envelope["event_type"],
                        envelope["generation"],
                        envelope["subject"],
                        envelope["occurred_at"],
                        envelope["run_id"],
                        payload_json,
                    ),
                )
                return int(cur.lastrowid)
            except sqlite3.IntegrityError as exc:
                existing = self._conn.execute(
                    "SELECT * FROM event_log WHERE event_id = ?", (envelope["event_id"],)
                ).fetchone()
                if existing is None:
                    raise ValueError(f"Invalid generation or constraint error: {exc}") from exc
                if (
                    existing["event_type"] == envelope["event_type"]
                    and existing["generation"] == envelope["generation"]
                    and existing["subject"] == envelope["subject"]
                    and existing["occurred_at"] == envelope["occurred_at"]
                    and existing["run_id"] == envelope["run_id"]
                    and existing["payload_json"] == payload_json
                ):
                    raise DuplicateRecordError(
                        f"Duplicate identical event_id '{envelope['event_id']}'"
                    ) from exc
                raise ConflictError(
                    f"Conflicting payload for event_id '{envelope['event_id']}'"
                ) from exc

    def replay(
        self,
        *,
        generation: int,
        last_event_id: str | None = None,
        run_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if generation < 1:
            raise ValueError("generation must be >= 1")
        after_seq = 0
        if last_event_id is not None:
            row = self._conn.execute(
                "SELECT seq FROM event_log WHERE generation = ? AND event_id = ?",
                (generation, last_event_id),
            ).fetchone()
            if row is None:
                raise ValueError(
                    f"Unknown Last-Event-ID '{last_event_id}' for generation {generation}"
                )
            after_seq = int(row["seq"])

        params: list[Any] = [generation, after_seq]
        extra = ""
        if run_id is not None:
            extra = " AND run_id = ?"
            params.append(run_id)
        rows = self._conn.execute(
            f"""
            SELECT * FROM event_log
            WHERE generation = ? AND seq > ?{extra}
            ORDER BY seq ASC
            """,
            params,
        ).fetchall()
        return [
            {
                "schema_version": r["schema_version"],
                "event_id": r["event_id"],
                "event_type": r["event_type"],
                "generation": r["generation"],
                "subject": r["subject"],
                "occurred_at": r["occurred_at"],
                "run_id": r["run_id"],
                "payload": json.loads(r["payload_json"]),
            }
            for r in rows
        ]
