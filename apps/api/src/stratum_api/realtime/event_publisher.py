"""Persistent worker-facing event publisher backed by SQLite EventStore."""

from __future__ import annotations

import datetime as dt
import hashlib
from typing import Any

from stratum_api.database.errors import DuplicateRecordError
from stratum_api.realtime.event_store import ALLOWED_EVENT_TYPES, EventStore


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_deterministic_event_id(
    *, event_type: str, generation: int, run_id: str, subject: str
) -> str:
    raw = f"{event_type}|{generation}|{run_id}|{subject}".encode("utf-8")
    return "ev-" + hashlib.sha256(raw).hexdigest()[:24]


class SQLiteEventPublisher:
    """Publishes contract-valid H-002 events into the shared SQLite EventStore."""

    def __init__(self, store: EventStore) -> None:
        self._store = store

    def publish(
        self,
        *,
        event_type: str,
        generation: int,
        run_id: str,
        subject: str,
        payload: dict[str, Any] | None = None,
        occurred_at: str | None = None,
        event_id: str | None = None,
    ) -> tuple[str, bool]:
        """Append event to EventStore.

        Returns ``(event_id, created)``. Duplicate identical retries return
        ``(event_id, False)`` without duplicating stored rows.
        """
        if event_type not in ALLOWED_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type: {event_type!r}")
        eid = event_id or make_deterministic_event_id(
            event_type=event_type,
            generation=generation,
            run_id=run_id,
            subject=subject,
        )
        envelope = {
            "schema_version": "1.0.0",
            "event_id": eid,
            "event_type": event_type,
            "generation": generation,
            "subject": subject,
            "occurred_at": occurred_at or _utc_now(),
            "run_id": run_id,
            "payload": payload if payload is not None else {},
        }
        try:
            self._store.append(envelope)
            return eid, True
        except DuplicateRecordError:
            return eid, False
