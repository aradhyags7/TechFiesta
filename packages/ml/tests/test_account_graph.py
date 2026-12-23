import unittest
from dataclasses import replace

from stratum_ml.features import FEATURE_NAMES, build_account_features
from stratum_ml.graphs.account_graph import build_account_graph
from synthetic_split_fixture import load_snapshot_fixture


class AccountGraphTest(unittest.TestCase):
    def setUp(self):
        self.snapshots, self.batches, _ = load_snapshot_fixture()

    def test_fixture_uses_historical_edges_and_stable_node_indices(self):
        expected_edges = (
            ((0, 1), (1, 2)),
            ((0, 1, 2), (1, 2, 0)),
            ((0, 1, 2, 0), (1, 2, 0, 2)),
        )
        for snapshot, batch, (sources, destinations) in zip(self.snapshots, self.batches, expected_edges, strict=True):
            with self.subTest(snapshot_id=snapshot.snapshot_id):
                graph = build_account_graph(snapshot, replace(batch, rows=tuple(reversed(batch.rows))))
                self.assertEqual(graph.account_ids, ("A", "B", "C"))
                self.assertEqual(graph.account_rows, batch.rows)
                self.assertEqual(graph.forward_edge_index, (sources, destinations))
                self.assertEqual(graph.reverse_edge_index, (destinations, sources))
                self.assertEqual(graph.transfers, snapshot.transfers)
                self.assertEqual([transfer.transaction_id for transfer in graph.transfers],
                                 [f"L2-TX-{i:02}" for i in range(1, len(sources) + 1)])
                self.assertEqual(graph.dataset_id, batch.dataset_id)
                self.assertEqual(graph.snapshot_id, batch.snapshot_id)
                self.assertEqual(graph.as_of, batch.as_of)
                self.assertEqual(graph.currency, batch.currency)
                self.assertEqual(graph.feature_version, batch.feature_version)

    def test_node_values_distinguish_missing_from_observed_zero(self):
        graph = build_account_graph(self.snapshots[0], self.batches[0])
        self.assertEqual([len(row) for row in graph.node_values], [len(FEATURE_NAMES)] * 3)
        self.assertEqual([len(row) for row in graph.missing_mask], [len(FEATURE_NAMES)] * 3)
        ratio = FEATURE_NAMES.index("out_in_ratio_7d")
        inbound_count = FEATURE_NAMES.index("in_count_24h")
        self.assertEqual(graph.node_values[0][inbound_count], 0)
        self.assertFalse(graph.missing_mask[0][inbound_count])
        self.assertEqual(graph.node_values[0][ratio], 0)
        self.assertTrue(graph.missing_mask[0][ratio])
        self.assertEqual(graph.node_values[1][ratio], 0.9)
        self.assertFalse(graph.missing_mask[1][ratio])

    def test_graph_preserves_parallel_edges_and_an_isolated_roster_account(self):
        snapshot = self.snapshots[0]
        parallel = replace(snapshot.transfers[1], transaction_id="parallel")
        foreign = replace(snapshot.transfers[1], transaction_id="foreign", destination_account_id="D", currency="USD")
        snapshot = replace(snapshot, transfers=snapshot.transfers + (foreign, parallel))
        batch = build_account_features(snapshot, currency="INR", account_ids=("D",))
        graph = build_account_graph(snapshot, batch)

        self.assertEqual(graph.account_ids, ("A", "B", "C", "D"))
        self.assertEqual(graph.forward_edge_index, ((0, 1, 1), (1, 2, 2)))
        self.assertEqual(graph.reverse_edge_index, ((1, 2, 2), (0, 1, 1)))
        self.assertEqual(graph.transfers[-1], parallel)
        self.assertEqual(len(graph.transfers), 3)

    def test_empty_graph_has_two_empty_edge_index_rows(self):
        snapshot = replace(self.snapshots[0], transfers=())
        graph = build_account_graph(snapshot, build_account_features(snapshot, currency="INR"))
        self.assertEqual(graph.account_ids, ())
        self.assertEqual(graph.forward_edge_index, ((), ()))
        self.assertEqual(graph.reverse_edge_index, ((), ()))
        self.assertEqual(graph.node_values, ())
        self.assertEqual(graph.missing_mask, ())

    def test_rejects_mismatched_snapshot_and_invalid_feature_rows(self):
        snapshot, batch = self.snapshots[0], self.batches[0]
        short_row = replace(batch.rows[0], values=batch.rows[0].values[:-1])
        non_finite = replace(batch.rows[0], values=(float("nan"),) + batch.rows[0].values[1:])
        for changed, error in (
            (replace(batch, dataset_id="other"), "must match the snapshot"),
            (replace(batch, snapshot_id="other"), "must match the snapshot"),
            (replace(batch, as_of=self.batches[1].as_of), "must match the snapshot"),
            (replace(batch, feature_version="other"), "Unsupported feature registry"),
            (replace(batch, rows=batch.rows + batch.rows[:1]), "Duplicate graph account"),
            (replace(batch, rows=(short_row,)), "Wrong feature count"),
            (replace(batch, rows=(non_finite,)), "Non-finite feature"),
            (replace(batch, rows=batch.rows[:2]), "Missing feature row.*'C'.*L2-TX-02"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                build_account_graph(snapshot, changed)

    def test_rejects_transfer_after_cutoff(self):
        future_transfers = replace(self.snapshots[0], transfers=self.snapshots[1].transfers)
        with self.assertRaisesRegex(ValueError, "L2-TX-03.*after the graph cutoff"):
            build_account_graph(future_transfers, self.batches[0])
