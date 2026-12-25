"""Lightweight in-process background worker draining accepted SQLite jobs.

- Opens a dedicated SQLite connection on the worker thread (never shared with API threads).
- Calls ``SQLiteJobStore.recover_interrupted_jobs()`` once at startup.
- Executes accepted jobs via ``JobExecutionService.execute(job_id)``.
- Prevents duplicate in-process execution of the same ``job_id``.
- Cleanly stops via ``threading.Event`` and ``thread.join()``.
"""

from __future__ import annotations

import pathlib
import sqlite3
import threading
from typing import Callable

from stratum_worker.jobs.executor import JobExecutionError, JobExecutionService
from stratum_worker.jobs.runner import InvestigationRunner
from stratum_worker.storage import SQLiteJobStore, SQLiteResultStore


def _open_worker_connection(db_path: str | pathlib.Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


class BackgroundJobWorker:
    """Daemon thread polling ``worker_jobs`` for ``accepted`` jobs."""

    def __init__(
        self,
        *,
        db_path: str | pathlib.Path,
        runner_factory: Callable[[sqlite3.Connection], InvestigationRunner],
        poll_interval_seconds: float = 0.1,
    ) -> None:
        self._db_path = pathlib.Path(db_path)
        self._runner_factory = runner_factory
        self._poll_interval = poll_interval_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        self.recovered_job_ids: list[str] = []

    def start(self) -> None:
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop, name="stratum-background-worker", daemon=True
            )
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run_loop(self) -> None:
        conn = _open_worker_connection(self._db_path)
        try:
            if self._stop_event.is_set():
                return

            job_store = SQLiteJobStore(conn)
            result_store = SQLiteResultStore(conn)
            self.recovered_job_ids = job_store.recover_interrupted_jobs()

            if self._stop_event.is_set():
                return

            runner = self._runner_factory(conn)
            if self._stop_event.is_set():
                return

            executor = JobExecutionService(job_store, result_store, runner)

            while not self._stop_event.is_set():
                rows = conn.execute(
                    "SELECT job_id FROM worker_jobs WHERE state = 'accepted' ORDER BY created_at ASC, job_id ASC"
                ).fetchall()
                if not rows:
                    self._stop_event.wait(self._poll_interval)
                    continue

                for row in rows:
                    if self._stop_event.is_set():
                        break
                    job_id = row["job_id"]
                    try:
                        executor.execute(job_id)
                    except JobExecutionError:
                        # Failure state and error_message are already persisted by JobExecutionService.
                        continue
        finally:
            conn.close()
