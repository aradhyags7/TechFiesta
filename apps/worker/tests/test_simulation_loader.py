"""Unit tests for SimulationDatasetLoader (Phase 4.3)."""

from __future__ import annotations

import unittest

from stratum_worker.pipeline.simulation_loader import SimulationDatasetLoader


class SimulationDatasetLoaderTests(unittest.TestCase):
    def test_distinct_seeds_produce_distinct_snapshots_without_truth(self) -> None:
        l1 = SimulationDatasetLoader(scenario_id="fan-in", seed=41, account_count=10, event_count=12)
        l2 = SimulationDatasetLoader(scenario_id="fan-in", seed=42, account_count=10, event_count=12)
        s1 = l1.load(dataset_id="ds-live", dataset_version="v1", snapshot_id="snap-1")
        s2 = l2.load(dataset_id="ds-live", dataset_version="v1", snapshot_id="snap-2")

        from stratum_ml.graphs.account_graph import AccountGraph

        self.assertEqual(s1.dataset_id, "ds-live")
        self.assertEqual(s1.snapshot_id, "snap-1")
        self.assertNotIn("truth", s1.payload)
        self.assertNotIn("ground_truth", s1.payload)
        self.assertEqual(set(s1.payload.keys()), {"batch", "manifest", "account_graph", "config"})
        self.assertIsInstance(s1.payload["config"], dict)
        self.assertGreater(s1.payload["config"]["gap_seconds"], 0)
        self.assertIsInstance(s1.payload["account_graph"], AccountGraph)
        self.assertEqual(s1.payload["account_graph"].dataset_id, "ds-live")
        self.assertEqual(s1.payload["account_graph"].snapshot_id, "snap-1")
        self.assertEqual(
            set(s1.payload["account_graph"].account_ids),
            set(s1.payload["manifest"]["graph"]["account_ids"]),
        )
        self.assertGreater(len(s1.payload["batch"]), 0)
        self.assertNotEqual(s1.payload["batch"], s2.payload["batch"])

        # Same seed is reproducible.
        s1_again = l1.load(dataset_id="ds-live", dataset_version="v1", snapshot_id="snap-1")
        self.assertEqual(s1.payload["batch"], s1_again.payload["batch"])
        self.assertEqual(s1.payload["account_graph"], s1_again.payload["account_graph"])


if __name__ == "__main__":
    unittest.main()
