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
import time
import uuid
from typing import Any, Callable, Iterable
from urllib.parse import parse_qs

from stratum_api.database.repositories import LineageRepository
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.middleware.auth import AuthenticationError, AuthProvider
from stratum_api.realtime.event_store import EventStore
from stratum_api.realtime.telemetry import build_telemetry_payload, record_latency_ms
from stratum_api.realtime.wsgi_sse import _extract_headers, make_sse_wsgi_app
from stratum_api.routes.v1 import ReadAPIRouter
from stratum_api.routes.v1.afce_api import AFCEJobsAPIRouter
from stratum_api.routes.v1.bystander_reviews_api import BystanderReviewsAPIRouter
from stratum_api.routes.v1.counterfactual_api import CounterfactualAPIRouter
from stratum_api.routes.v1.feedback_api import FeedbackAPIRouter
from stratum_api.routes.v1.runs_api import RunsAPIRouter


def _req_id() -> str:
    return f"req-{uuid.uuid4().hex[:12]}"


def _json_response(
    start_response: Callable[..., Any],
    status: int,
    payload: dict[str, Any],
) -> list[bytes]:
    reason = {
        200: "OK",
        201: "Created",
        202: "Accepted",
        400: "Bad Request",
        401: "Unauthorized",
        404: "Not Found",
        405: "Method Not Allowed",
        409: "Conflict",
        500: "Internal Server Error",
        501: "Not Implemented",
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
    bystander_reviews_router = BystanderReviewsAPIRouter(conn, auth)
    afce_jobs_router = AFCEJobsAPIRouter(conn, auth)
    counterfactual_router = CounterfactualAPIRouter(conn, auth)
    runs_router = RunsAPIRouter(conn, auth)
    sse_app = make_sse_wsgi_app(
        EventStore(conn),
        auth,
        poll_interval_seconds=poll_interval_seconds,
        max_polls=max_polls,
    )

    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        t0 = time.monotonic()
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "").rstrip("/")
        if path == "/api/v1/events":
            return sse_app(environ, start_response)

        def _finish(status: int, payload: dict[str, Any]) -> list[bytes]:
            record_latency_ms(int(round((time.monotonic() - t0) * 1000)))
            return _json_response(start_response, status, payload)

        headers = _extract_headers(environ)
        parts = [p for p in path.split("/") if p]
        if method == "POST" and path in ("/api/v1/runs", "/api/v1/simulations"):
            length = int(environ.get("CONTENT_LENGTH") or 0)
            if length > 65536:
                return _finish(
                    413,
                    {"schema_version": "1.0.0", "code": "payload_too_large", "message": "Request body exceeds 64 KB limit", "request_id": _req_id()},
                )
            raw = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _finish(
                    400,
                    {"schema_version": "1.0.0", "code": "invalid_json", "message": "Invalid JSON body", "request_id": _req_id()},
                )
            if path == "/api/v1/simulations" and isinstance(body, dict) and not body.get("dataset_id"):
                body = {**body, "dataset_id": "sim-live-demo"}
            status, payload = runs_router.create_run(body=body, headers=headers)
            return _finish(status, payload)

        if method == "POST" and path == "/api/v1/counterfactuals":
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _finish(
                    400,
                    {"schema_version": "1.0.0", "code": "invalid_json", "message": "Invalid JSON body", "request_id": _req_id()},
                )
            status, payload = counterfactual_router.submit(body=body, headers=headers)
            return _finish(status, payload)

        if method == "POST" and path == "/api/v1/analysis/afce":
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _finish(
                    400,
                    {"schema_version": "1.0.0", "code": "invalid_json", "message": "Invalid JSON body", "request_id": _req_id()},
                )
            status, payload = afce_jobs_router.submit(body=body, headers=headers)
            return _finish(status, payload)

        if (
            method == "POST"
            and len(parts) == 5
            and parts[0] == "api"
            and parts[1] == "v1"
            and parts[2] == "cases"
            and parts[4] == "bystander-reviews"
        ):
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return _finish(
                    400,
                    {"schema_version": "1.0.0", "code": "invalid_json", "message": "Invalid JSON body", "request_id": _req_id()},
                )
            status, payload = bystander_reviews_router.submit_review(
                case_id=parts[3], body=body, headers=headers
            )
            return _finish(status, payload)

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
                return _finish(
                    400,
                    {"schema_version": "1.0.0", "code": "invalid_json", "message": "Invalid JSON body", "request_id": _req_id()},
                )
            status, payload = feedback_router.submit_feedback(
                case_id=parts[3], body=body, headers=headers
            )
            return _finish(status, payload)

        # Require authentication on all v1 read routes.
        try:
            auth.authenticate(headers)
        except AuthenticationError as exc:
            return _finish(
                401,
                {"schema_version": "1.0.0", "code": "unauthorized", "message": str(exc), "request_id": _req_id()},
            )

        if method == "GET" and len(parts) == 4 and parts[:2] == ["api", "v1"] and parts[2] in ("runs", "simulations"):
            status, payload = runs_router.get_run(run_id=parts[3])
            return _finish(status, payload)

        if (
            method == "GET"
            and len(parts) == 5
            and parts[0] == "api"
            and parts[1] == "v1"
            and parts[2] == "cases"
            and parts[4] == "bystander-reviews"
        ):
            qs_br = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
            status, payload = bystander_reviews_router.list_reviews(
                case_id=parts[3], run_id=qs_br.get("run_id")
            )
            return _finish(status, payload)

        if method == "GET" and path == "/api/v1/telemetry":
            return _finish(200, build_telemetry_payload(conn))

        qs = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
        status, payload = read_router.dispatch(method, path, qs)
        if status == 404 and method == "GET" and len(parts) == 4 and parts[:3] == ["api", "v1", "analysis"] and parts[3]:
            pass
        if (
            status == 404
            and method == "GET"
            and len(parts) == 5
            and parts[:4] == ["api", "v1", "analysis", "afce"]
        ):
            job_status = afce_jobs_router.get_status(parts[4])
            if job_status is not None:
                status, payload = job_status
        return _finish(status, payload)

    return app
