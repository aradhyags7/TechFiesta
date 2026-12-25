import unittest
from dataclasses import replace

from stratum_ml.discovery.leiden import CandidateRing, CandidateRingBatch, LeidenConfig
from stratum_ml.discovery.seeds import suggest_seed_transactions
from stratum_ml.graphs.account_graph import build_account_graph
from synthetic_split_fixture import load_snapshot_fixture


class SeedHintsTest(unittest.TestCase):
    def setUp(self):
        snapshots, batches, _ = load_snapshot_fixture()
        self.graph = build_account_graph(snapshots[1], batches[1])
        self.ring = CandidateRing("fixture-ring", self.graph.snapshot_id, ("A", "B", "C"), 0.9)
        self.batch = CandidateRingBatch(
            self.graph.dataset_id, self.graph.snapshot_id, self.graph.as_of,
            self.graph.currency, self.graph.feature_version, "fixture-model", LeidenConfig(), 3, (self.ring,),
        )

    def test_internal_fallback_preserves_candidate_and_emits_v1_request(self):
        candidate = self.ring.as_v1_record()
        hints, = suggest_seed_transactions(self.graph, self.batch)
        self.assertEqual(hints.as_afce_request(run_id="fixture-run", max_states=100), {
            "schema_version": "1.0.0",
            "run_id": "fixture-run",
            "snapshot_id": self.graph.snapshot_id,
            "ring_id": self.ring.ring_id,
            "seed_transaction_ids": ["L2-TX-01"],
            "max_states": 100,
        })
        self.assertEqual(self.ring.as_v1_record(), candidate)

    def test_supported_internal_seed_precedes_unsupported_boundary(self):
        batch = replace(self.batch, rings=(replace(self.ring, account_ids=("A", "B")),))
        one, = suggest_seed_transactions(self.graph, batch)
        all_eligible, = suggest_seed_transactions(self.graph, batch, max_seeds=3)
        self.assertEqual(one.seed_transaction_ids, ("L2-TX-01",))
        self.assertEqual(all_eligible.seed_transaction_ids, ("L2-TX-01", "L2-TX-03"))

    def test_positive_reward_excludes_exact_gap_and_tied_timestamps(self):
        batch = replace(self.batch, rings=(replace(self.ring, account_ids=("A", "B")),))
        supported, = suggest_seed_transactions(self.graph, batch, max_forward_gap_seconds=301)
        unsupported, = suggest_seed_transactions(self.graph, batch, max_forward_gap_seconds=300)
        self.assertEqual(supported.seed_transaction_ids, ("L2-TX-01",))
        self.assertEqual(unsupported.seed_transaction_ids, ("L2-TX-03",))
        self.assertTrue(supported.has_supported_seed)
        self.assertFalse(unsupported.has_supported_seed)
        first, second, third = self.graph.transfers
        tied = replace(self.graph, transfers=(first, replace(second, timestamp=first.timestamp), third))
        hints, = suggest_seed_transactions(tied, batch)
        self.assertEqual(hints.seed_transaction_ids, ("L2-TX-03",))

    def test_empty_seed_hints_cannot_become_a_request(self):
        hints, = suggest_seed_transactions(replace(self.graph, transfers=()), self.batch)
        with self.assertRaisesRegex(ValueError, "no observed seed"):
            hints.as_afce_request(run_id="fixture-run", max_states=100)

    def test_rejects_wrong_snapshot_or_candidate_membership(self):
        with self.assertRaisesRegex(ValueError, "graph used to produce"):
            suggest_seed_transactions(self.graph, replace(self.batch, snapshot_id="other"))
        batch = replace(self.batch, rings=(replace(self.ring, account_ids=("A", "D")),))
        with self.assertRaisesRegex(ValueError, "outside the graph"):
            suggest_seed_transactions(self.graph, batch)

    def test_rejects_invalid_state_budget(self):
        hints, = suggest_seed_transactions(self.graph, self.batch)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            hints.as_afce_request(run_id="fixture-run", max_states=0)

    def test_amlsim_daily_window_172800_boundaries(self):
        """Matches crates/daily-window.json (gap_seconds=172800): next-day supported, tied/exact-2d/3d unsupported."""
        batch = replace(self.batch, rings=(replace(self.ring, account_ids=("A", "B")),))
        first, second, third = self.graph.transfers
        base_ts = "2017-02-07T00:00:00Z"
        for label, next_ts, expected_supported in (
            ("same-day tie", "2017-02-07T00:00:00Z", False),
            ("next-day (+1d)", "2017-02-08T00:00:00Z", True),
            ("exact two-day (+2d)", "2017-02-09T00:00:00Z", False),
            ("three-day (+3d)", "2017-02-10T00:00:00Z", False),
        ):
            with self.subTest(case=label):
                graph = replace(
                    self.graph,
                    as_of="2017-02-11T00:00:00Z",
                    transfers=(
                        replace(first, timestamp=base_ts),
                        replace(second, timestamp=next_ts),
                        replace(third, timestamp=base_ts),
                    ),
                )
                dated_batch = replace(batch, as_of="2017-02-11T00:00:00Z")
                hints, = suggest_seed_transactions(graph, dated_batch, max_forward_gap_seconds=172800)
                self.assertEqual(hints.has_supported_seed, expected_supported)
