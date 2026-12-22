"""Unified stdlib WSGI application entrypoint for STRATUM v1 API.

Exposes:
- GET  /api/v1/events                   (SSE replay + live tailing)
- POST /api/v1/cases/{case_id}/feedback (authenticated feedback + atomic audit)
- GET  /api/v1/...                      (authenticated v1 read routes)

Fails closed if no AuthProvider is supplied. Do NOT use TestAuthProvider in production.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable, Iterable
from urllib.parse import parse_qs

from stratum_api.database.repositories import LineageRepository
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.middleware.auth import AuthenticationError, AuthProvider
from stratum_api.realtime.event_store import EventStore
from stratum_api.realtime.wsgi_sse import _extract_headers, make_sse_wsgi_app
from stratum_api.routes.v1 import ReadAPIRouter
from stratum_api.routes.v1.feedback_api import FeedbackAPIRouter


def _json_response(
    start_response: Callable[..., Any],
    status: int,
    payload: dict[str, Any],
) -> list[bytes]:
    reason = {
        200: "OK",
        201: "Created",
        400: "Bad Request",
        401: "Unauthorized",
        404: "Not Found",
        405: "Method Not Allowed",
        409: "Conflict",
        500: "Internal Server Error",
    }.get(status, "OK")
    start_response(f"{status} {reason}", [("Content-Type", "application/json; charset=utf-8")])
    return [json.dumps(payload).encode("utf-8")]


def create_wsgi_app(
    conn: sqlite3.Connection,
    auth: AuthProvider,
    *,
    poll_interval_seconds: float = 0.25,
    max_polls: int | None = None,
) -> Callable[[dict[str, Any], Callable[..., Any]], Iterable[bytes]]:
    """Create the unified WSGI app. Raises ValueError if ``auth`` is None."""
    if auth is None:
        raise ValueError("An explicit AuthProvider is required (fail-closed)")

    read_router = ReadAPIRouter(ReadQueryRepository(conn))
    feedback_router = FeedbackAPIRouter(LineageRepository(conn), auth)
    sse_app = make_sse_wsgi_app(
        EventStore(conn),
        auth,
        poll_interval_seconds=poll_interval_seconds,
        max_polls=max_polls,
    )

    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "").rstrip("/")
        if path == "/api/v1/events":
            return sse_app(environ, start_response)

        headers = _extract_headers(environ)
        parts = [p for p in path.split("/") if p]
        if (
            method == "POST"
            and len(parts) == 5
            and parts[0] == "api"
            and parts[1] == "v1"
            and parts[2] == "cases"
            and parts[4] == "feedback"
        ):
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _json_response(
                    start_response,
                    400,
                    {"schema_version": "1.0.0", "code": "invalid_json", "message": "Invalid JSON body"},
                )
            status, payload = feedback_router.submit_feedback(
                case_id=parts[3], body=body, headers=headers
            )
            return _json_response(start_response, status, payload)

        # Require authentication on all v1 read routes.
        try:
            auth.authenticate(headers)
        except AuthenticationError as exc:
            return _json_response(
                start_response,
                401,
                {"schema_version": "1.0.0", "code": "unauthorized", "message": str(exc)},
            )

        qs = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
        status, payload = read_router.dispatch(method, path, qs)
        return _json_response(start_response, status, payload)

    return app
