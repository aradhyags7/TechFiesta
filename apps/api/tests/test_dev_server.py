"""Tests for dev_server synthetic seeding and thread-safe concurrent requests."""

from __future__ import annotations

import concurrent.futures
import io
import json
import pathlib

from stratum_api.database import apply_migrations, connect
from stratum_api.dev_server import make_thread_safe_wsgi_app, seed_synthetic_database
from stratum_api.middleware.auth import TestAuthProvider


def test_seed_is_idempotent_and_uses_syn_ids(tmp_path: pathlib.Path) -> None:
    db = tmp_path / "dev.db"
    conn = connect(db)
    apply_migrations(conn)
    seed_synthetic_database(conn)
    seed_synthetic_database(conn)  # safe repeat
    assert conn.execute("SELECT COUNT(*) FROM cases WHERE case_id='SYN-CASE-1'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM event_log WHERE event_id='SYN-EVT-1'").fetchone()[0] == 1
    conn.close()


def test_concurrent_requests_do_not_share_sqlite_connection(tmp_path: pathlib.Path) -> None:
    db = tmp_path / "concurrent.db"
    conn = connect(db)
    apply_migrations(conn)
    seed_synthetic_database(conn)
    conn.close()

    app = make_thread_safe_wsgi_app(db, TestAuthProvider(), max_polls=0)

    def _get(path: str) -> tuple[str, dict[str, object]]:
        captured: dict[str, object] = {}

        def start_response(status: str, hdrs: list[tuple[str, str]]) -> None:
            captured["status"] = status

        env = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "CONTENT_LENGTH": "0",
            "wsgi.input": io.BytesIO(b""),
            "HTTP_X_TEST_REVIEWER_ID": "analyst-1",
        }
        data = b"".join(app(env, start_response))
        return str(captured["status"]), json.loads(data.decode("utf-8"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = [
            pool.submit(_get, p)
            for p in ["/api/v1/cases", "/api/v1/cases/SYN-CASE-1", "/api/v1/events/generations"] * 4
        ]
        results = [f.result() for f in futures]

    assert all(status == "200 OK" for status, _ in results)


def test_optional_worker_lifecycle(tmp_path: pathlib.Path) -> None:
    from stratum_api.dev_server import start_optional_worker

    db = tmp_path / "worker_lifecycle.db"
    conn = connect(db)
    apply_migrations(conn)
    conn.close()

    assert start_optional_worker(db_path=db, enabled=False) is None

    worker = start_optional_worker(db_path=db, enabled=True)
    assert worker is not None and worker.is_running
    worker.stop()
    assert not worker.is_running


def test_resolve_checkpoint_path_explicit_selection() -> None:
    import pytest
    from stratum_api.dev_server import resolve_checkpoint_path

    sim_path = resolve_checkpoint_path("sim-live-demo", models_dir="M:/models")
    aml_path = resolve_checkpoint_path("amlsim-24k", models_dir="M:/models")
    assert sim_path.name == "sim-live-demo-graphsage-v1.pt"
    assert aml_path.name == "amlsim-24k-graphsage-std-v1.pt"
    with pytest.raises(ValueError, match="No GraphSAGE checkpoint configured"):
        resolve_checkpoint_path("unknown-dataset", models_dir="M:/models")
