"""Framework-agnostic v1 Read API router backed by ReadQueryRepository.

NOTE: Authentication middleware is not yet wired on this branch.
Do not expose these routes publicly without auth/access-control middleware.
"""

from __future__ import annotations

from typing import Any
import uuid

from stratum_api.database.repositories.read_queries import (
    DEFAULT_PAGE_SIZE,
    InvalidCursorError,
    ReadQueryRepository,
)


def _error(status: int, code: str, message: str) -> tuple[int, dict[str, Any]]:
    return status, {
        "schema_version": "1.0.0",
        "code": code,
        "message": message,
        "request_id": f"req-{uuid.uuid4().hex[:12]}",
    }


def _paginated(items: list[dict[str, Any]], next_cursor: str | None) -> tuple[int, dict[str, Any]]:
    return 200, {
        "schema_version": "1.0.0",
        "items": items,
        "next_cursor": next_cursor,
    }


def _csv_param(query: dict[str, str], name: str) -> list[str]:
    raw = query.get(name, "").strip()
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


class ReadAPIRouter:
    """Dispatches ``GET /api/v1/...`` read requests to ``ReadQueryRepository``."""

    def __init__(self, repo: ReadQueryRepository) -> None:
        self._repo = repo

    def dispatch(
        self,
        method: str,
        path: str,
        query: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if method.upper() != "GET":
            return _error(405, "method_not_allowed", f"Method '{method}' is not allowed on read API")
        params = query or {}
        clean = path.rstrip("/")
        prefix = "/api/v1"
        if not clean.startswith(prefix):
            return _error(404, "not_found", "Route not found")
        rel = clean[len(prefix) :]
        parts = [p for p in rel.split("/") if p]

        try:
            if parts == ["cases"]:
                raw_limit = params.get("limit")
                limit = int(raw_limit) if raw_limit is not None else DEFAULT_PAGE_SIZE
                items, next_cursor = self._repo.list_cases(
                    limit=limit,
                    cursor=params.get("cursor"),
                    dataset_id=params.get("dataset_id"),
                )
                return _paginated(items, next_cursor)

            if len(parts) == 2 and parts[0] == "cases":
                case = self._repo.get_case(parts[1])
                if case is None:
                    return _error(404, "not_found", f"Case '{parts[1]}' not found")
                return 200, case

            if len(parts) == 3 and parts[0] == "cases" and parts[2] == "explanations":
                case = self._repo.get_case(parts[1])
                if case is None:
                    return _error(404, "not_found", f"Case '{parts[1]}' not found")
                return 200, _paginated(self._repo.list_case_explanations(parts[1]), None)

            if len(parts) == 3 and parts[0] == "cases" and parts[2] == "audit-events":
                case = self._repo.get_case(parts[1])
                if case is None:
                    return _error(404, "not_found", f"Case '{parts[1]}' not found")
                return _paginated(self._repo.list_case_audit_events(parts[1]), None)

            if len(parts) == 3 and parts[0] == "cases" and parts[2] == "report":
                report = self._repo.get_case_report(parts[1])
                if report is None:
                    return _error(404, "not_found", f"Case '{parts[1]}' not found")
                return 200, report

            if parts == ["events", "generations"]:
                return _paginated(
                    self._repo.list_event_generations(run_id=params.get("run_id")),
                    None,
                )

            if parts == ["snapshots"]:
                return _paginated(self._repo.list_snapshots(dataset_id=params.get("dataset_id")), None)

            if parts == ["rings"]:
                snapshot_id = params.get("snapshot_id")
                if not snapshot_id:
                    return _error(400, "invalid_request", "Missing required query parameter 'snapshot_id'")
                return _paginated(
                    self._repo.list_rings(snapshot_id=snapshot_id, dataset_id=params.get("dataset_id")),
                    None,
                )

            if len(parts) == 3 and parts[0] == "rings" and parts[2] == "roles":
                snapshot_id = params.get("snapshot_id")
                if not snapshot_id:
                    return _error(400, "invalid_request", "Missing required query parameter 'snapshot_id'")
                return _paginated(
                    self._repo.list_ring_roles(
                        ring_id=parts[1], snapshot_id=snapshot_id, dataset_id=params.get("dataset_id")
                    ),
                    None,
                )

            if len(parts) == 3 and parts[0] == "rings" and parts[2] == "timeline":
                return _paginated(
                    self._repo.list_ring_timelines(ring_id=parts[1], dataset_id=params.get("dataset_id")),
                    None,
                )

            if len(parts) == 3 and parts[0] == "rings" and parts[2] == "emergence":
                return _paginated(
                    self._repo.list_ring_emergence(
                        ring_id=parts[1], dataset_id=params.get("dataset_id")
                    ),
                    None,
                )

            if parts == ["risk-scores"]:
                account_ids = _csv_param(params, "account_ids")
                as_of = params.get("as_of")
                dataset_id = params.get("dataset_id")
                if not account_ids or not as_of or not dataset_id:
                    return _error(
                        400,
                        "invalid_request",
                        "Query parameters 'account_ids', 'as_of', and 'dataset_id' are required",
                    )
                return _paginated(
                    self._repo.get_risk_scores(
                        account_ids=account_ids, as_of=as_of, dataset_id=dataset_id
                    ),
                    None,
                )

            if len(parts) == 3 and parts[0] == "analysis" and parts[1] == "afce":
                analysis = self._repo.get_afce_analysis(parts[2])
                if analysis is None:
                    return _error(404, "not_found", f"AFCE run '{parts[2]}' not found")
                return 200, analysis

            if parts == ["evidence"]:
                ids = _csv_param(params, "ids")
                if not ids:
                    return _error(400, "invalid_request", "Missing required query parameter 'ids'")
                return _paginated(
                    self._repo.get_evidence_by_ids(evidence_ids=ids, dataset_id=params.get("dataset_id")),
                    None,
                )

            if parts == ["network-links"]:
                return _paginated(
                    self._repo.list_network_links(dataset_id=params.get("dataset_id")), None
                )

            if parts == ["operations"]:
                return _paginated(
                    self._repo.list_operations(dataset_id=params.get("dataset_id")), None
                )

            if parts == ["fingerprints"]:
                return _paginated(
                    self._repo.list_fingerprints(
                        dataset_id=params.get("dataset_id"),
                        snapshot_id=params.get("snapshot_id"),
                        ring_id=params.get("ring_id"),
                    ),
                    None,
                )

            if parts == ["allocations"]:
                run_id = params.get("run_id", "").strip()
                if not run_id:
                    return _error(400, "invalid_request", "Missing required query parameter 'run_id'")
                raw_limit = params.get("limit")
                if raw_limit is None or raw_limit == "":
                    limit = 50
                else:
                    try:
                        limit = int(raw_limit)
                    except ValueError:
                        return _error(400, "invalid_request", "Query parameter 'limit' must be an integer")
                items, next_cursor = self._repo.list_allocations(
                    run_id=run_id,
                    dataset_id=params.get("dataset_id"),
                    snapshot_id=params.get("snapshot_id"),
                    limit=limit,
                    cursor=params.get("cursor"),
                )
                return _paginated(items, next_cursor)

            if parts == ["activity", "totals"]:
                dataset_id = params.get("dataset_id", "").strip()
                if not dataset_id:
                    return _error(400, "invalid_request", "Missing required query parameter 'dataset_id'")
                return 200, self._repo.get_activity_totals(
                    dataset_id=dataset_id,
                    snapshot_id=params.get("snapshot_id"),
                )

            if parts == ["accounts"]:
                dataset_id = params.get("dataset_id", "").strip()
                snapshot_id = params.get("snapshot_id", "").strip()
                if not dataset_id or not snapshot_id:
                    return _error(400, "invalid_request", "Query parameters 'dataset_id' and 'snapshot_id' are required")
                raw_limit = params.get("limit")
                limit = 50 if raw_limit is None or raw_limit == "" else int(raw_limit)
                items, next_cursor = self._repo.list_accounts(
                    dataset_id=dataset_id, snapshot_id=snapshot_id, limit=limit, cursor=params.get("cursor")
                )
                return _paginated(items, next_cursor)

            if len(parts) == 2 and parts[0] == "accounts":
                dataset_id = params.get("dataset_id", "").strip()
                snapshot_id = params.get("snapshot_id", "").strip()
                if not dataset_id or not snapshot_id:
                    return _error(400, "invalid_request", "Query parameters 'dataset_id' and 'snapshot_id' are required")
                return 200, self._repo.get_account_detail(
                    account_id=parts[1], dataset_id=dataset_id, snapshot_id=snapshot_id
                )

            if len(parts) == 3 and parts[0] == "accounts" and parts[2] == "counterparties":
                dataset_id = params.get("dataset_id", "").strip()
                snapshot_id = params.get("snapshot_id", "").strip()
                if not dataset_id or not snapshot_id:
                    return _error(400, "invalid_request", "Query parameters 'dataset_id' and 'snapshot_id' are required")
                raw_limit = params.get("limit")
                limit = 50 if raw_limit is None or raw_limit == "" else int(raw_limit)
                items, next_cursor = self._repo.list_account_counterparties(
                    account_id=parts[1], dataset_id=dataset_id, snapshot_id=snapshot_id, limit=limit, cursor=params.get("cursor")
                )
                return _paginated(items, next_cursor)

            if parts == ["transactions"]:
                dataset_id = params.get("dataset_id", "").strip()
                if not dataset_id:
                    return _error(400, "invalid_request", "Missing required query parameter 'dataset_id'")
                raw_limit = params.get("limit")
                if raw_limit is None or raw_limit == "":
                    limit = DEFAULT_PAGE_SIZE
                else:
                    try:
                        limit = int(raw_limit)
                    except ValueError:
                        return _error(400, "invalid_request", "Query parameter 'limit' must be an integer")
                items, next_cursor = self._repo.list_transactions(
                    dataset_id=dataset_id,
                    snapshot_id=params.get("snapshot_id"),
                    account_id=params.get("account_id"),
                    transaction_ids=_csv_param(params, "ids") or None,
                    limit=limit,
                    cursor=params.get("cursor"),
                )
                return _paginated(items, next_cursor)

            return _error(404, "not_found", f"Route '{path}' not found")
        except InvalidCursorError as exc:
            return _error(400, "invalid_cursor", str(exc))
        except LookupError as exc:
            return _error(404, "not_found", str(exc))
        except ValueError as exc:
            return _error(400, "invalid_request", str(exc))
