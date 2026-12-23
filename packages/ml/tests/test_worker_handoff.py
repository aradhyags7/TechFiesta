import unittest
from dataclasses import replace

from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.inference.handoff import prepare_worker_handoff
from stratum_ml.training.graphsage import GraphSAGEConfig, train_graphsage
from stratum_ml.training.split import build_chronological_split
from synthetic_split_fixture import load_chronological_fixture, load_snapshot_fixture


class WorkerHandoffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        snapshots, batches, _ = load_snapshot_fixture()
        _, labels, boundaries = load_chronological_fixture()
        split = build_chronological_split(batches, labels, boundaries=boundaries)
        cls.graphs = [build_account_graph(s, b) for s, b in zip(snapshots, batches, strict=True)]
        cls.model = train_graphsage(
            cls.graphs[:1], split, model_version="graphsage-fixture-v1", config=GraphSAGEConfig(embedding_dim=4)
        )

    def test_repeated_inference_preserves_ids_and_separates_snapshots(self):
        validation, test = self.graphs[1:]
        first = prepare_worker_handoff(self.model, validation)
        self.assertEqual(first, prepare_worker_handoff(self.model, validation))
        later = prepare_worker_handoff(self.model, test)
        self.assertTrue(set(first.inference_result["score_ids"]).isdisjoint(later.inference_result["score_ids"]))
        for graph, result in ((validation, first), (test, later)):
            with self.subTest(snapshot=graph.snapshot_id):
                self.assertEqual(result.inference_result["snapshot_id"], graph.snapshot_id)
                self.assertEqual(result.inference_result["score_ids"], [row["score_id"] for row in result.risk_scores])
                self.assertEqual(tuple(row["account_id"] for row in result.embeddings), graph.account_ids)
                self.assertTrue(all(len(row["vector"]) == 4 for row in result.embeddings))
                candidate, = result.candidates
                self.assertEqual(candidate.ring.ring_id, candidate.hints.ring_id)
                self.assertEqual(candidate.ring.snapshot_id, candidate.hints.snapshot_id)
                self.assertEqual(candidate.hints.seed_transaction_ids, ("L2-TX-01",))

    def test_empty_graph_cannot_produce_a_v1_inference_result(self):
        graph = replace(self.graphs[1], account_rows=(), transfers=(), forward_edge_index=((), ()))
        with self.assertRaisesRegex(ValueError, "requires at least one scored account"):
            prepare_worker_handoff(self.model, graph)
