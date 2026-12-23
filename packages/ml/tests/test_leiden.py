import unittest
from dataclasses import replace
from statistics import mean

from stratum_ml.discovery.leiden import detect_candidate_rings
from stratum_ml.features import build_account_features
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.training.graphsage import (
    GraphSAGEAccountScore,
    GraphSAGEConfig,
    GraphSAGEScoreBatch,
    score_graphsage,
    train_graphsage,
)
from stratum_ml.training.split import build_chronological_split
from synthetic_split_fixture import load_chronological_fixture, load_snapshot_fixture


class LeidenCandidateTest(unittest.TestCase):
    def setUp(self):
        self.snapshots, batches, _ = load_snapshot_fixture()
        self.graphs = [
            build_account_graph(snapshot, batch) for snapshot, batch in zip(self.snapshots, batches, strict=True)
        ]

    def scores(self, graph, rows):
        return GraphSAGEScoreBatch(
            dataset_id=graph.dataset_id,
            snapshot_id=graph.snapshot_id,
            as_of=graph.as_of,
            currency=graph.currency,
            feature_version=graph.feature_version,
            model_version="graphsage-controlled",
            rows=tuple(GraphSAGEAccountScore(*row) for row in rows),
        )

    def test_fitted_graphsage_embeddings_produce_one_candidate_per_held_out_snapshot(self):
        batches, labels, boundaries = load_chronological_fixture()
        split = build_chronological_split(batches, labels, boundaries=boundaries)
        model = train_graphsage(
            self.graphs[:1], split, model_version="graphsage-fixture-v1", config=GraphSAGEConfig(embedding_dim=4)
        )
        ring_ids = set()
        for graph in self.graphs[1:]:
            with self.subTest(snapshot_id=graph.snapshot_id):
                scores = score_graphsage(model, graph)
                result = detect_candidate_rings(graph, scores)
                self.assertEqual(result.model_version, model.model_version)
                self.assertEqual(result.projected_edge_count, 3)
                self.assertEqual(len(result.rings), 1)
                ring = result.rings[0]
                self.assertEqual(ring.account_ids, ("A", "B", "C"))
                self.assertAlmostEqual(ring.score, mean(row.score for row in scores.rows))
                self.assertEqual(ring.as_v1_record(), {
                    "schema_version": "1.0.0",
                    "ring_id": ring.ring_id,
                    "snapshot_id": graph.snapshot_id,
                    "account_ids": ["A", "B", "C"],
                    "score": ring.score,
                })
                reordered = replace(scores, rows=scores.rows[::-1])
                self.assertEqual(detect_candidate_rings(graph, reordered), result)
                ring_ids.add(ring.ring_id)
        self.assertEqual(len(ring_ids), 2)

    def test_embedding_similarity_keeps_only_the_supported_pair(self):
        graph = self.graphs[2]
        scores = self.scores(graph, (("A", 0.2, (1.0, 0.0)), ("B", 0.8, (2.0, 0.0)), ("C", 1.0, (-1.0, 0.0))))
        result = detect_candidate_rings(graph, scores)
        self.assertEqual(result.projected_edge_count, 1)
        self.assertEqual([(ring.account_ids, ring.score) for ring in result.rings], [(('A', 'B'), 0.5)])

    def test_identical_embeddings_with_no_observed_link_do_not_form_a_ring(self):
        graph = self.graphs[0]
        scores = self.scores(graph, (("A", 0.9, (1.0, 0.0)), ("B", 0.8, (0.0, 0.0)), ("C", 0.9, (1.0, 0.0))))
        result = detect_candidate_rings(graph, scores)
        self.assertEqual(result.projected_edge_count, 0)
        self.assertEqual(result.rings, ())

    def test_separate_observed_groups_keep_separate_ranked_scores(self):
        first, second = self.snapshots[0].transfers
        second = replace(second, source_account_id="D", destination_account_id="E")
        snapshot = replace(self.snapshots[0], transfers=(first, second))
        graph = build_account_graph(snapshot, build_account_features(snapshot, currency="INR"))
        scores = self.scores(graph, (
            ("A", 0.25, (1.0,)), ("B", 0.25, (1.0,)), ("D", 0.75, (1.0,)), ("E", 0.75, (1.0,)),
        ))
        rings = detect_candidate_rings(graph, scores).rings
        self.assertEqual([(ring.account_ids, ring.score) for ring in rings], [(('D', 'E'), 0.75), (('A', 'B'), 0.25)])

    def test_rejects_mismatched_snapshots_and_invalid_scores(self):
        graph = self.graphs[2]
        scores = self.scores(graph, (("A", 0.2, (1.0,)), ("B", 0.8, (1.0,)), ("C", 1.0, (1.0,))))
        first, *others = scores.rows
        for batch, error in (
            (replace(scores, as_of=self.graphs[1].as_of), "match the graph"),
            (replace(scores, rows=tuple(others)), "cover exactly the graph accounts"),
            (replace(scores, rows=(first,) + scores.rows), "Duplicate GraphSAGE score"),
            (replace(scores, rows=(replace(first, embedding=(1.0, 2.0)), *others)), "same dimension"),
            (replace(scores, rows=(replace(first, embedding=(float("nan"),)), *others)), "nonempty finite embedding"),
            (replace(scores, rows=(replace(first, score=1.5), *others)), "finite score in"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                detect_candidate_rings(graph, batch)
