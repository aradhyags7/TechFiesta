"""Minimal stdlib WSGI streaming adapter for GET /api/v1/events (SSE) with live tailing."""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Iterable, Iterator
from urllib.parse import parse_qs

from stratum_api.middleware.auth import AuthenticationError, AuthProvider

from .event_store import EventStore
from .sse import format_sse_event, format_sse_heartbeat


def _extract_headers(environ: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for key, value in environ.items():
        if key.startswith("HTTP_") and isinstance(value, str):
            name = key[5:].replace("_", "-").lower()
            headers[name] = value
    return headers


def make_sse_wsgi_app(
    store: EventStore,
    auth: AuthProvider,
    *,
    include_heartbeat: bool = True,
    poll_interval_seconds: float = 0.25,
    max_polls: int | None = 0,
    heartbeat_every_polls: int = 4,
) -> Callable[[dict[str, Any], Callable[..., Any]], Iterable[bytes]]:
    """Build a PEP 3333 WSGI streaming app serving ``GET /api/v1/events``.

    Set ``max_polls=None`` for indefinite live tailing until client disconnect.
    ``max_polls=0`` (default) replays currently stored events plus optional heartbeat.
    """

    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "").rstrip("/")
        if path != "/api/v1/events":
            body = json.dumps({"schema_version": "1.0.0", "code": "not_found", "message": "Not found"}).encode("utf-8")
            start_response("404 Not Found", [("Content-Type", "application/json")])
            return [body]
        if method != "GET":
            body = json.dumps({"schema_version": "1.0.0", "code": "method_not_allowed", "message": "GET only"}).encode("utf-8")
            start_response("405 Method Not Allowed", [("Content-Type", "application/json")])
            return [body]

        headers = _extract_headers(environ)
        try:
            auth.authenticate(headers)
        except AuthenticationError as exc:
            body = json.dumps({"schema_version": "1.0.0", "code": "unauthorized", "message": str(exc)}).encode("utf-8")
            start_response("401 Unauthorized", [("Content-Type", "application/json")])
            return [body]

        qs = parse_qs(environ.get("QUERY_STRING", ""))
        raw_gen = qs.get("generation", [None])[0]
        try:
            generation = int(raw_gen) if raw_gen is not None else 0
            if generation < 1:
                raise ValueError("generation query parameter must be an integer >= 1")
            run_id = qs.get("run_id", [None])[0]
            last_event_id = headers.get("last-event-id") or None
            events = store.replay(
                generation=generation, last_event_id=last_event_id, run_id=run_id
            )
        except ValueError as exc:
            body = json.dumps({"schema_version": "1.0.0", "code": "invalid_request", "message": str(exc)}).encode("utf-8")
            start_response("400 Bad Request", [("Content-Type", "application/json")])
            return [body]

        start_response(
            "200 OK",
            [
                ("Content-Type", "text/event-stream; charset=utf-8"),
                ("Cache-Control", "no-cache"),
                ("Connection", "keep-alive"),
            ],
        )

        def _stream() -> Iterator[bytes]:
            cursor_id = last_event_id
            try:
                for ev in events:
                    yield format_sse_event(ev).encode("utf-8")
                    cursor_id = ev["event_id"]
                if include_heartbeat and max_polls == 0:
                    yield format_sse_heartbeat().encode("utf-8")
                    return

                polls = 0
                while max_polls is None or polls < max_polls:
                    time.sleep(poll_interval_seconds)
                    polls += 1
                    new_events = store.replay(
                        generation=generation, last_event_id=cursor_id, run_id=run_id
                    )
                    if new_events:
                        for ev in new_events:
                            yield format_sse_event(ev).encode("utf-8")
                            cursor_id = ev["event_id"]
                    elif include_heartbeat and polls % heartbeat_every_polls == 0:
                        yield format_sse_heartbeat().encode("utf-8")
            except GeneratorExit:
                return

        return _stream()

    return app
