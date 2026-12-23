"""v1 authenticated case feedback and audit endpoint.

Endpoint: POST /api/v1/cases/{case_id}/feedback
- Accepts only ``{"decision": "approve" | "clear"}``.
- Rejects client-supplied reviewer_id, actor_id, event_id, or timestamps.
- Derives reviewer_id strictly from AuthProvider.
- Atomically persists feedback and investigation/audit-event via LineageRepository.
- Neither decision automatically freezes accounts or invents case.status transitions.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Mapping
import uuid

from stratum_api.database.errors import ConflictError, DuplicateRecordError, NotFoundError
from stratum_api.database.repositories import LineageRepository
from stratum_api.middleware.auth import AuthenticationError, AuthProvider

_ALLOWED_DECISIONS = frozenset({"approve", "clear"})
_ALLOWED_FIELDS = frozenset({"decision"})


def _error(status: int, code: str, message: str) -> tuple[int, dict[str, Any]]:
    return status, {
        "schema_version": "1.0.0",
        "code": code,
        "message": message,
        "request_id": f"req-{uuid.uuid4().hex[:12]}",
    }


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FeedbackAPIRouter:
    """Handles ``POST /api/v1/cases/{case_id}/feedback``."""

    def __init__(self, repo: LineageRepository, auth: AuthProvider) -> None:
        self._repo = repo
        self._auth = auth

    def submit_feedback(
        self,
        *,
        case_id: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> tuple[int, dict[str, Any]]:
        try:
            ctx = self._auth.authenticate(headers)
        except AuthenticationError as exc:
            return _error(401, "unauthorized", str(exc))

        if not isinstance(body, Mapping):
            return _error(400, "invalid_request", "Request body must be a JSON object")

        extra = set(body.keys()) - _ALLOWED_FIELDS
        if extra:
            return _error(
                400,
                "invalid_request",
                f"Unexpected fields are not permitted: {sorted(extra)}",
            )

        decision = body.get("decision")
        if decision not in _ALLOWED_DECISIONS:
            return _error(
                400,
                "invalid_request",
                "decision must be 'approve' or 'clear'",
            )

        feedback_id = f"fb-{uuid.uuid4().hex}"
        audit_event_id = f"aud-{uuid.uuid4().hex}"
        reviewed_at = _utc_now()

        try:
            self._repo.record_feedback(
                feedback_id=feedback_id,
                audit_event_id=audit_event_id,
                case_id=case_id,
                decision=decision,
                authenticated_reviewer_id=ctx.reviewer_id,
                reviewed_at=reviewed_at,
            )
        except NotFoundError:
            return _error(404, "not_found", f"Case '{case_id}' not found")
        except (DuplicateRecordError, ConflictError) as exc:
            return _error(409, "conflict", str(exc))

        return 201, {
            "schema_version": "1.0.0",
            "event_id": audit_event_id,
            "case_id": case_id,
            "actor_id": ctx.reviewer_id,
            "action": f"feedback.{decision}",
            "timestamp": reviewed_at,
        }
