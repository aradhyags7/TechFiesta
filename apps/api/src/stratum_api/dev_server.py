"""Local development server and idempotent SYN- synthetic seed for STRATUM API.

Usage:
    python -m stratum_api.dev_server --host 127.0.0.1 --port 8000 --db stratum-dev.db --seed synthetic

Uses ``TestAuthProvider`` (dev/test only — NEVER expose publicly).
Opens a dedicated SQLite connection per request so threaded WSGI servers
never share a single ``sqlite3.Connection`` across threads.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
from socketserver import ThreadingMixIn
from typing import Any, Callable, Iterable
from wsgiref.simple_server import WSGIServer, make_server

from stratum_api.app import create_wsgi_app
from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import AuthProvider, TestAuthProvider


class ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def seed_synthetic_database(conn: sqlite3.Connection) -> None:
    """Idempotently populate clearly marked ``SYN-`` records for local UI development."""
    apply_migrations(conn)
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO datasets (dataset_id, created_at) VALUES (?, ?)",
            ("SYN-DS-1", "2026-01-01T00:00:00Z"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO snapshots (dataset_id, snapshot_id, as_of, currency) VALUES (?, ?, ?, ?)",
            ("SYN-DS-1", "SYN-SNAP-1", "2026-01-14T23:59:59Z", "USD"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO investigation_runs (run_id, dataset_id, snapshot_id, currency, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("SYN-RUN-1", "SYN-DS-1", "SYN-SNAP-1", "USD", "completed", "2026-01-15T00:00:00Z"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO cases (case_id, dataset_id, status, current_run_id, ring_ids_json, evidence_ids_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "SYN-CASE-1",
                "SYN-DS-1",
                "open",
                "SYN-RUN-1",
                json.dumps(["SYN-RING-1"]),
                json.dumps(["SYN-EV-1"]),
                "2026-01-15T00:00:00Z",
            ),
        )
        conn.execute(
            "INSERT OR IGNORE INTO case_runs (case_id, run_id, is_current, linked_at) VALUES (?, ?, 1, ?)",
            ("SYN-CASE-1", "SYN-RUN-1", "2026-01-15T00:00:00Z"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO risk_scores (score_id, dataset_id, snapshot_id, run_id, currency, account_id, model_version, score, as_of) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("SYN-SCORE-1", "SYN-DS-1", "SYN-SNAP-1", "SYN-RUN-1", "USD", "SYN-ACCT-1", "syn-v1", 0.75, "2026-01-14T23:59:59Z"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO afce_results (run_id, dataset_id, snapshot_id, currency, allocation_ids_json, evidence_ids_json, budget_exhausted, lineage_ring_ids_json) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
            ("SYN-RUN-1", "SYN-DS-1", "SYN-SNAP-1", "USD", json.dumps(["SYN-ALLOC-1"]), json.dumps(["SYN-EV-1"]), json.dumps({"SYN-SNAP-1": "SYN-RING-1"})),
        )
        conn.execute(
            "INSERT OR IGNORE INTO search_metrics (run_id, dataset_id, snapshot_id, currency, explored, pruned, elapsed_ms) VALUES (?, ?, ?, ?, 12, 3, 4)",
            ("SYN-RUN-1", "SYN-DS-1", "SYN-SNAP-1", "USD"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO evidence_records (dataset_id, snapshot_id, run_id, currency, evidence_source, evidence_id, transaction_ids_json, observed_at) VALUES (?, ?, ?, ?, 'afce_evidence', ?, ?, ?)",
            ("SYN-DS-1", "SYN-SNAP-1", "SYN-RUN-1", "USD", "SYN-EV-1", json.dumps(["SYN-TX-1"]), "2026-01-14T23:59:59Z"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO event_generations (generation, run_id, created_at) VALUES (1, 'SYN-RUN-1', '2026-01-15T00:00:00Z')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO event_log (event_id, schema_version, event_type, generation, subject, occurred_at, run_id, payload_json) VALUES ('SYN-EVT-1', '1.0.0', 'analysis.completed', 1, 'SYN-RUN-1', '2026-01-15T00:00:00Z', 'SYN-RUN-1', '{}')"
        )


def make_thread_safe_wsgi_app(
    db_path: str | pathlib.Path,
    auth: AuthProvider,
    *,
    poll_interval_seconds: float = 0.25,
    max_polls: int | None = None,
) -> Callable[[dict[str, Any], Callable[..., Any]], Iterable[bytes]]:
    """Wrap ``create_wsgi_app`` with one SQLite connection per request."""

    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> Iterable[bytes]:
        conn = connect(db_path)
        wsgi_app = create_wsgi_app(
            conn,
            auth,
            poll_interval_seconds=poll_interval_seconds,
            max_polls=max_polls,
        )
        body_iter = wsgi_app(environ, start_response)

        def _closing_iter() -> Iterable[bytes]:
            try:
                yield from body_iter
            finally:
                conn.close()

        return _closing_iter()

    return app


DATASET_CHECKPOINTS: dict[str, str] = {
    "sim-live-demo": "sim-live-demo-graphsage-v1.pt",
    "amlsim-24k": "amlsim-24k-graphsage-std-v1.pt",
}


def resolve_checkpoint_path(
    dataset_id: str,
    *,
    models_dir: str | pathlib.Path | None = None,
) -> pathlib.Path:
    """Resolve the explicit GraphSAGE checkpoint path for a known dataset_id."""
    import os

    filename = DATASET_CHECKPOINTS.get(dataset_id)
    if filename is None:
        raise ValueError(
            f"No GraphSAGE checkpoint configured for dataset_id {dataset_id!r}. "
            f"Supported datasets: {sorted(DATASET_CHECKPOINTS)}"
        )
    base = (
        pathlib.Path(models_dir)
        if models_dir is not None
        else (pathlib.Path(os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home())) / "STRATUM" / "models")
    )
    return base / filename


def build_default_runner_factory(
    *,
    checkpoint_path: str | pathlib.Path | None = None,
    cli_path: str | pathlib.Path | None = None,
    dataset_id: str = "sim-live-demo",
) -> Callable[[sqlite3.Connection], Any]:
    """Construct a real ``PipelineInvestigationRunner`` factory for ``--enable-worker``."""
    from stratum_worker.pipeline.adapters import SubprocessAFCEAdapter
    from stratum_worker.pipeline.afce_input import default_daily_window_policy_path
    from stratum_worker.pipeline.intelligence_adapter import StratumIntelligenceAdapter
    from stratum_worker.pipeline.ml_adapter import GraphSAGEMLAdapter
    from stratum_worker.pipeline.persistence_adapter import SQLiteLineagePersistenceAdapter
    from stratum_worker.pipeline.runner import PipelineInvestigationRunner
    from stratum_worker.pipeline.simulation_loader import SimulationDatasetLoader

    ckpt = (
        pathlib.Path(checkpoint_path)
        if checkpoint_path is not None
        else resolve_checkpoint_path(dataset_id)
    )
    cli = pathlib.Path(
        cli_path
        or (pathlib.Path(__file__).resolve().parents[4] / "crates" / "target" / "release" / "stratum-cli.exe")
    )
    policy_path = default_daily_window_policy_path()

    def _factory(conn: sqlite3.Connection) -> Any:
        return PipelineInvestigationRunner(
            dataset_loader=SimulationDatasetLoader(),
            ml_adapter=GraphSAGEMLAdapter.from_checkpoint(ckpt),
            afce_adapter=SubprocessAFCEAdapter(cli_path=cli),
            intelligence_adapter=StratumIntelligenceAdapter(),
            persistence_adapter=SQLiteLineagePersistenceAdapter(conn),
            daily_window_policy_path=policy_path,
        )

    return _factory


def start_optional_worker(
    *,
    db_path: str | pathlib.Path,
    enabled: bool,
    runner_factory: Callable[[sqlite3.Connection], Any] | None = None,
) -> Any | None:
    """Start exactly one ``BackgroundJobWorker`` when ``enabled=True``."""
    if not enabled:
        return None
    from stratum_worker.jobs.background import BackgroundJobWorker

    if runner_factory is None:
        runner_factory = build_default_runner_factory()

    worker = BackgroundJobWorker(db_path=db_path, runner_factory=runner_factory)
    worker.start()
    return worker


def main() -> None:
    parser = argparse.ArgumentParser(description="STRATUM local development API server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="stratum-dev.db")
    parser.add_argument("--seed", choices=["none", "synthetic"], default="none")
    parser.add_argument("--enable-worker", action="store_true")
    args = parser.parse_args()

    init_conn = connect(args.db)
    apply_migrations(init_conn)
    if args.seed == "synthetic":
        seed_synthetic_database(init_conn)
    init_conn.close()

    worker = start_optional_worker(db_path=args.db, enabled=args.enable_worker)
    app = make_thread_safe_wsgi_app(args.db, TestAuthProvider())
    try:
        with make_server(args.host, args.port, app, server_class=ThreadedWSGIServer) as httpd:
            print(
                f"STRATUM dev server listening on http://{args.host}:{args.port} "
                f"(db={args.db}, worker={'enabled' if worker else 'disabled'})",
                flush=True,
            )
            httpd.serve_forever()
    finally:
        if worker is not None:
            worker.stop()


if __name__ == "__main__":
    main()
