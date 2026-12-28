"""H-010 Bystander Review API: append-only individual account reviews."""

from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any, Mapping
import uuid

from stratum_api.middleware.auth import AuthenticationError, AuthProvider


ALLOWED_BYSTANDER_DECISIONS = frozenset(
    {"bystander_confirmed", "involvement_suspected", "needs_more_evidence"}
)


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _req_id() -> str:
    return f"req-{uuid.uuid4().hex[:12]}"


def _error(status: int, code: str, message: str) -> tuple[int, dict[str, Any]]:
    return status, {
        "schema_version": "1.0.0",
        "code": code,
        "message": message,
        "request_id": _req_id(),
    }


class BystanderReviewsAPIRouter:
    """Handles POST/GET /api/v1/cases/{case_id}/bystander-reviews."""

    def __init__(self, conn: sqlite3.Connection, auth: AuthProvider) -> None:
        self._conn = conn
        self._auth = auth

    def submit_review(
        self,
        *,
        case_id: str,
        body: Any,
        headers: Mapping[str, str],
    ) -> tuple[int, dict[str, Any]]:
        try:
            ctx = self._auth.authenticate(headers)
        except AuthenticationError as exc:
            return _error(401, "unauthorized", str(exc))

        if not isinstance(body, dict):
            return _error(400, "invalid_request", "Request body must be a JSON object")

        run_id = body.get("run_id")
        account_id = body.get("account_id")
        decision = body.get("decision")
        if not isinstance(run_id, str) or not run_id.strip():
            return _error(400, "invalid_request", "Field 'run_id' must be a non-empty string")
        if not isinstance(account_id, str) or not account_id.strip():
            return _error(400, "invalid_request", "Field 'account_id' must be a non-empty string")
        if not isinstance(decision, str) or decision not in ALLOWED_BYSTANDER_DECISIONS:
            return _error(
                400,
                "invalid_request",
                f"Field 'decision' must be one of {sorted(ALLOWED_BYSTANDER_DECISIONS)}",
            )
        run_id = run_id.strip()
        account_id = account_id.strip()

        case_run = self._conn.execute(
            "SELECT 1 FROM case_runs WHERE case_id = ? AND run_id = ? LIMIT 1",
            (case_id, run_id),
        ).fetchone()
        if case_run is None:
            return _error(404, "not_found", f"Run '{run_id}' is not part of case '{case_id}'")

        assessment = self._conn.execute(
            "SELECT 1 FROM bystander_assessments WHERE run_id = ? AND account_id = ? LIMIT 1",
            (run_id, account_id),
        ).fetchone()
        if assessment is None:
            return _error(
                404,
                "not_found",
                f"No bystander assessment found for account '{account_id}' in run '{run_id}'",
            )

        review_id = f"brev-{uuid.uuid4().hex[:16]}"
        reviewer_id = ctx.reviewer_id
        reviewed_at = _utc_now()

        with self._conn:
            self._conn.execute(
                "INSERT INTO bystander_reviews "
                "(review_id, schema_version, case_id, run_id, account_id, decision, reviewer_id, reviewed_at) "
                "VALUES (?, '1.0.0', ?, ?, ?, ?, ?, ?)",
                (review_id, case_id, run_id, account_id, decision, reviewer_id, reviewed_at),
            )

        return 201, {
            "schema_version": "1.0.0",
            "review_id": review_id,
            "case_id": case_id,
            "run_id": run_id,
            "account_id": account_id,
            "decision": decision,
            "reviewer_id": reviewer_id,
            "reviewed_at": reviewed_at,
        }

    def list_reviews(
        self,
        *,
        case_id: str,
        run_id: str | None,
    ) -> tuple[int, dict[str, Any]]:
        if not run_id or not run_id.strip():
            return _error(400, "invalid_request", "Query parameter 'run_id' is required")
        run_id = run_id.strip()

        case_run = self._conn.execute(
            "SELECT 1 FROM case_runs WHERE case_id = ? AND run_id = ? LIMIT 1",
            (case_id, run_id),
        ).fetchone()
        if case_run is None:
            return _error(404, "not_found", f"Run '{run_id}' is not part of case '{case_id}'")

        rows = self._conn.execute(
            "SELECT schema_version, review_id, case_id, run_id, account_id, "
            "decision, reviewer_id, reviewed_at "
            "FROM bystander_reviews "
            "WHERE case_id = ? AND run_id = ? "
            "ORDER BY reviewed_at DESC, rowid DESC",
            (case_id, run_id),
        ).fetchall()
        items = [
            {
                "schema_version": r[0],
                "review_id": r[1],
                "case_id": r[2],
                "run_id": r[3],
                "account_id": r[4],
                "decision": r[5],
                "reviewer_id": r[6],
                "reviewed_at": r[7],
            }
            for r in rows
        ]
        return 200, {
            "schema_version": "1.0.0",
            "items": items,
            "next_cursor": None,
        }
