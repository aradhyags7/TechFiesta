"""SSE formatting and authenticated replay endpoint (GET /api/v1/events)."""

from __future__ import annotations

import json
from typing import Any, Mapping

from stratum_api.middleware.auth import AuthenticationError, AuthProvider

from .event_store import EventStore


def format_sse_event(envelope: dict[str, Any]) -> str:
    data = json.dumps(envelope, sort_keys=True, separators=(",", ":"))
    return f"id: {envelope['event_id']}\nevent: {envelope['event_type']}\ndata: {data}\n\n"


def format_sse_heartbeat(comment: str = "keepalive") -> str:
    return f": {comment}\n\n"


class SSEReplayEndpoint:
    """Renders ordered SSE replay frames for ``GET /api/v1/events``."""

    def __init__(self, store: EventStore, auth: AuthProvider) -> None:
        self._store = store
        self._auth = auth

    def stream(
        self,
        *,
        generation: int,
        headers: Mapping[str, str],
        run_id: str | None = None,
        include_heartbeat: bool = True,
    ) -> tuple[int, dict[str, str], str]:
        try:
            self._auth.authenticate(headers)
        except AuthenticationError as exc:
            body = json.dumps({"schema_version": "1.0.0", "code": "unauthorized", "message": str(exc)})
            return 401, {"Content-Type": "application/json"}, body

        normalized = {k.lower(): v for k, v in headers.items()}
        last_event_id = normalized.get("last-event-id") or None

        try:
            events = self._store.replay(
                generation=generation, last_event_id=last_event_id, run_id=run_id
            )
        except ValueError as exc:
            body = json.dumps({"schema_version": "1.0.0", "code": "invalid_request", "message": str(exc)})
            return 400, {"Content-Type": "application/json"}, body

        frames = [format_sse_event(ev) for ev in events]
        if include_heartbeat:
            frames.append(format_sse_heartbeat())
        return (
            200,
            {"Content-Type": "text/event-stream", "Cache-Control": "no-cache"},
            "".join(frames),
        )
