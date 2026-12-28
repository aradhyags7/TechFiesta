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
        # Distinct snapshots sharing a dataset must have disjoint transaction IDs.
        ids1 = {tx["transaction_id"] for tx in s1.payload["batch"]}
        ids2 = {tx["transaction_id"] for tx in s2.payload["batch"]}
        self.assertTrue(ids1.isdisjoint(ids2))

        # Same seed is reproducible.
        s1_again = l1.load(dataset_id="ds-live", dataset_version="v1", snapshot_id="snap-1")
        self.assertEqual(s1.payload["batch"], s1_again.payload["batch"])
        self.assertEqual(s1.payload["account_graph"], s1_again.payload["account_graph"])

    def test_per_run_overrides_do_not_cross_contaminate_defaults(self) -> None:
        loader = SimulationDatasetLoader(
            scenario_id="fan-in",
            seed=42,
            account_count=10,
            event_count=12,
        )
        default_a = loader.load(dataset_id="ds-live", dataset_version="v1", snapshot_id="snap-a")
        overridden = loader.load(
            dataset_id="ds-live",
            dataset_version="v1",
            snapshot_id="snap-b",
            scenario_id="multi-layer-chain",
            seed=99,
            event_count=8,
        )
        default_b = loader.load(dataset_id="ds-live", dataset_version="v1", snapshot_id="snap-a")

        # Per-run override changes generated output and preserves GroundTruth isolation.
        self.assertEqual(len(overridden.payload["batch"]), 8)
        self.assertNotEqual(default_a.payload["batch"], overridden.payload["batch"])
        self.assertNotIn("truth", overridden.payload)
        self.assertNotIn("ground_truth", overridden.payload)

        # Subsequent default call is unaffected by the previous override.
        self.assertEqual(default_a.payload["batch"], default_b.payload["batch"])
        self.assertEqual(len(default_b.payload["batch"]), 12)


if __name__ == "__main__":
    unittest.main()
