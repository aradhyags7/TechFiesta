"""Phase 4.3C: End-to-end integration test for POST /api/v1/runs -> PipelineInvestigationRunner."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from stratum_api.database import apply_migrations, connect
from stratum_api.middleware.auth import TestAuthProvider
from stratum_api.routes.v1.runs_api import RunsAPIRouter
from stratum_worker.models import WorkerJobRequest
from stratum_worker.pipeline.adapters import AFCEOutput, IntelligenceOutput
from stratum_worker.pipeline.persistence_adapter import SQLiteLineagePersistenceAdapter
from stratum_worker.pipeline.runner import PipelineInvestigationRunner
from stratum_worker.pipeline.simulation_loader import SimulationDatasetLoader


class _RecordingML:
    def __init__(self) -> None:
        self.seen_payload_keys: list[set[str]] = []
        self.seen_batches: list[list[dict[str, object]]] = []

    def infer(self, snapshot, *, run_id: str, max_forward_gap_seconds: int = 600):
        self.seen_payload_keys.append(set(snapshot.payload.keys()))
        self.seen_batches.append(list(snapshot.payload["batch"]))
        return {"run_id": run_id, "risk_scores": []}


class _StubAFCE:
    def run(self, request, *, snapshot):
        return AFCEOutput(
            run_id=request["run_id"],
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            currency=snapshot.currency,
            result={
                "run_id": request["run_id"],
                "allocation_ids": [],
                "evidence_ids": [],
                "budget_exhausted": False,
            },
            metrics={"explored": 1, "pruned": 0, "elapsed_ms": 0},
        )


class _StubIntelligence:
    def process(self, afce_output, *, snapshot):
        return IntelligenceOutput()


class Phase4WorkerE2ETests(unittest.TestCase):
    def test_two_distinct_runs_propagate_ids_and_isolate_truth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect(str(pathlib.Path(tmp) / "e2e.db"))
            apply_migrations(conn)
            try:
                router = RunsAPIRouter(conn, TestAuthProvider())
                hdrs = {"x-test-reviewer-id": "rev-e2e"}

                s1, r1 = router.create_run(body={"dataset_id": "ds-sim", "seed": 11}, headers=hdrs)
                s2, r2 = router.create_run(body={"dataset_id": "ds-sim", "seed": 12}, headers=hdrs)
                self.assertEqual((s1, s2), (202, 202))
                self.assertNotEqual(r1["run_id"], r2["run_id"])
                self.assertNotEqual(r1["snapshot_id"], r2["snapshot_id"])
                self.assertNotEqual(r1["case_id"], r2["case_id"])

                ml = _RecordingML()
                for seed, rec in ((11, r1), (12, r2)):
                    runner = PipelineInvestigationRunner(
                        dataset_loader=SimulationDatasetLoader(
                            scenario_id="fan-in", seed=seed, account_count=10, event_count=12
                        ),
                        ml_adapter=ml,
                        afce_adapter=_StubAFCE(),
                        intelligence_adapter=_StubIntelligence(),
                        persistence_adapter=SQLiteLineagePersistenceAdapter(conn),
                    )
                    runner.run(
                        WorkerJobRequest(
                            schema_version="1.0.0",
                            job_id=rec["run_id"],
                            dataset_id=rec["dataset_id"],
                            dataset_version="v1",
                            snapshot_id=rec["snapshot_id"],
                            configuration={"run_id": rec["run_id"]},
                        )
                    )

                # GroundTruth never reached ML inference.
                for keys in ml.seen_payload_keys:
                    self.assertNotIn("truth", keys)
                    self.assertNotIn("ground_truth", keys)
                # Distinct seeds produced distinct transaction contents.
                self.assertNotEqual(ml.seen_batches[0], ml.seen_batches[1])
                # Both runs are persisted and queryable.
                for rec in (r1, r2):
                    st, body = router.get_run(run_id=rec["run_id"])
                    self.assertEqual(st, 200)
                    self.assertEqual(body["snapshot_id"], rec["snapshot_id"])
                    self.assertEqual(body["case_id"], rec["case_id"])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
