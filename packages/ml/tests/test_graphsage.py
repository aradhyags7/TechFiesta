import math
import unittest
from dataclasses import replace

import torch

from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.models.graphsage import DirectedGraphSAGE
from stratum_ml.training.graphsage import (
    GraphSAGEConfig,
    _graph_tensors,
    score_graphsage,
    train_feature_only_control,
    train_graphsage,
)
from stratum_ml.training.split import SplitPartition, build_chronological_split
from synthetic_split_fixture import load_chronological_fixture, load_snapshot_fixture


SMOKE_CONFIG = GraphSAGEConfig(embedding_dim=4)


class GraphSAGETrainingTest(unittest.TestCase):
    def setUp(self):
        snapshots, batches, _ = load_snapshot_fixture()
        _, labels, boundaries = load_chronological_fixture()
        self.split = build_chronological_split(batches, labels, boundaries=boundaries)
        self.graphs = [build_account_graph(snapshot, batch) for snapshot, batch in zip(snapshots, batches, strict=True)]

    def train(self, split=None, graphs=None, config=SMOKE_CONFIG):
        return train_graphsage(
            self.graphs[:1] if graphs is None else graphs,
            self.split if split is None else split,
            model_version="graphsage-fixture-v1",
            config=config,
        )

    def test_supervised_training_and_held_out_scores_and_embeddings(self):
        model = self.train()
        self.assertEqual((model.training_positives, model.training_negatives), (1, 1))
        self.assertEqual(model.training_label_cutoff, self.split.boundaries.validation_start)
        self.assertEqual(len(model.training_loss), SMOKE_CONFIG.epochs + 1)
        self.assertTrue(all(math.isfinite(loss) for loss in model.training_loss))
        self.assertLess(model.training_loss[-1], model.training_loss[0])

        for graph in self.graphs[1:]:
            with self.subTest(snapshot=graph.snapshot_id):
                scored = score_graphsage(model, graph)
                self.assertEqual(scored.model_version, "graphsage-fixture-v1")
                self.assertEqual(
                    (scored.dataset_id, scored.snapshot_id, scored.as_of),
                    (graph.dataset_id, graph.snapshot_id, graph.as_of),
                )
                self.assertEqual((scored.currency, scored.feature_version), (graph.currency, graph.feature_version))
                self.assertEqual([row.account_id for row in scored.rows], ["A", "B", "C"])
                for row in scored.rows:
                    self.assertTrue(0.0 <= row.score <= 1.0)
                    self.assertEqual(len(row.embedding), SMOKE_CONFIG.embedding_dim)
                    self.assertTrue(all(math.isfinite(value) for value in row.embedding))
                self.assertGreater(len({row.embedding for row in scored.rows}), 1)

    def test_ineligible_and_held_out_labels_do_not_change_fit(self):
        with_labels = self.train()
        training_targets_only = replace(
            self.split,
            train=SplitPartition(self.split.train.supervised_examples),
            validation=SplitPartition(()),
            test=SplitPartition(()),
        )
        confirmed_only = self.train(split=training_targets_only)
        self.assertEqual(with_labels.training_loss, confirmed_only.training_loss)
        self.assertEqual(score_graphsage(with_labels, self.graphs[2]), score_graphsage(confirmed_only, self.graphs[2]))

    def test_training_requires_both_classes_and_the_matching_historical_graph(self):
        positive_only = SplitPartition(tuple(example for example in self.split.train.examples if example.target != 0))
        with self.assertRaisesRegex(ValueError, "confirmed positive and negative"):
            self.train(split=replace(self.split, train=positive_only))
        with self.assertRaisesRegex(ValueError, "Missing training graph"):
            self.train(graphs=[])
        with self.assertRaisesRegex(ValueError, "at or after the training freeze"):
            self.train(graphs=self.graphs[:2])

    def test_positive_weight_changes_fit_without_using_held_out_labels(self):
        config = replace(SMOKE_CONFIG, positive_class_weight=4.0)
        weighted = self.train(config=config)
        without_held_out = self.train(
            split=replace(self.split, validation=SplitPartition(()), test=SplitPartition(())), config=config,
        )
        self.assertEqual(weighted.training_loss, without_held_out.training_loss)
        self.assertEqual(score_graphsage(weighted, self.graphs[1]), score_graphsage(without_held_out, self.graphs[1]))
        self.assertNotEqual(score_graphsage(weighted, self.graphs[1]), score_graphsage(self.train(), self.graphs[1]))
        with self.assertRaisesRegex(ValueError, "positive_class_weight"):
            replace(config, positive_class_weight=0.0)

    def test_focal_loss_changes_fit_without_using_held_out_labels(self):
        config = replace(SMOKE_CONFIG, focal_gamma=2.0)
        focal = self.train(config=config)
        train_only = replace(self.split, validation=SplitPartition(()), test=SplitPartition(()))
        self.assertEqual(focal.training_loss, self.train(split=train_only, config=config).training_loss)
        self.assertNotEqual(score_graphsage(focal, self.graphs[1]), score_graphsage(self.train(), self.graphs[1]))
        with self.assertRaisesRegex(ValueError, "focal_gamma"):
            replace(config, focal_gamma=-1.0)

    def test_training_rejects_feature_rows_that_do_not_match_the_split(self):
        graph = self.graphs[0]
        modified = replace(graph.account_rows[0], values=(99,) + graph.account_rows[0].values[1:])
        modified_graph = replace(graph, account_rows=(modified,) + graph.account_rows[1:])
        with self.assertRaisesRegex(ValueError, "Graph features do not match training row 'A'"):
            self.train(graphs=[modified_graph])

    def test_scoring_uses_the_two_directed_relations(self):
        model = self.train()
        graph = self.graphs[1]
        original = score_graphsage(model, graph)
        # Swap the relations while keeping node features fixed to check direction sensitivity.
        swapped = score_graphsage(model, replace(graph, forward_edge_index=graph.reverse_edge_index))
        self.assertNotEqual(original.rows[0].embedding, swapped.rows[0].embedding)

    def test_message_history_matches_explicit_recent_edges(self):
        recent = self.train(config=replace(SMOKE_CONFIG, message_history_days=1))
        graph = self.graphs[2]
        last_source, last_destination = (row[-1:] for row in graph.forward_edge_index)
        recent_edges = replace(graph, transfers=graph.transfers[-1:], forward_edge_index=(last_source, last_destination))
        unbounded = replace(recent, config=SMOKE_CONFIG)
        self.assertEqual(score_graphsage(recent, graph), score_graphsage(unbounded, recent_edges))
        self.assertNotEqual(score_graphsage(recent, graph), score_graphsage(unbounded, graph))

    def test_distinct_counterparties_deduplicates_after_cutoff_filtering(self):
        graph = self.graphs[2]
        newest = graph.transfers[-1]
        source, destination = (row[-1] for row in graph.forward_edge_index)
        expanded = replace(graph, transfers=(*graph.transfers, newest, newest), forward_edge_index=(
            (*graph.forward_edge_index[0], source, destination), (*graph.forward_edge_index[1], destination, source),
        ))
        config = replace(SMOKE_CONFIG, message_history_days=1, distinct_counterparties=True)
        _, forward, reverse = _graph_tensors(expanded, config)
        self.assertEqual(forward.tolist(), [[source, destination], [destination, source]])
        self.assertEqual(reverse.tolist(), [[destination, source], [source, destination]])

    def test_residual_head_starts_identical_then_learns_with_graph_embeddings(self):
        base_config = replace(SMOKE_CONFIG, epochs=1)
        residual_config = replace(base_config, residual_self_head=True)

        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(SMOKE_CONFIG.seed)
            base_net = DirectedGraphSAGE(24, base_config.hidden_channels, base_config.embedding_dim)
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(SMOKE_CONFIG.seed)
            residual_net = DirectedGraphSAGE(
                24, residual_config.hidden_channels, residual_config.embedding_dim, residual_self_head=True,
            )
        self.assertIsNone(base_net.residual)
        self.assertIsNotNone(residual_net.residual)
        self.assertTrue(torch.equal(residual_net.residual.weight, torch.zeros_like(residual_net.residual.weight)))

        tensors = _graph_tensors(self.graphs[1], base_config)
        base_logits, base_emb = base_net(*tensors)
        res_logits, res_emb = residual_net(*tensors)
        self.assertTrue(torch.equal(base_logits, res_logits))
        self.assertTrue(torch.equal(base_emb, res_emb))

        base_model = self.train(config=SMOKE_CONFIG)
        residual_model = self.train(config=replace(SMOKE_CONFIG, residual_self_head=True))
        self.assertFalse(torch.equal(
            residual_model.network.residual.weight,
            torch.zeros_like(residual_model.network.residual.weight),
        ))
        self.assertTrue(residual_model.network.residual.weight.grad is not None)
        self.assertGreater(residual_model.network.residual.weight.grad.abs().sum().item(), 0.0)
        self.assertNotEqual(score_graphsage(base_model, self.graphs[1]), score_graphsage(residual_model, self.graphs[1]))

        original = score_graphsage(residual_model, self.graphs[1])
        swapped = score_graphsage(
            residual_model, replace(self.graphs[1], forward_edge_index=self.graphs[1].reverse_edge_index),
        )
        self.assertNotEqual(original.rows[0].embedding, swapped.rows[0].embedding)

        train_only = replace(self.split, validation=SplitPartition(()), test=SplitPartition(()))
        residual_train_only = self.train(split=train_only, config=replace(SMOKE_CONFIG, residual_self_head=True))
        self.assertEqual(residual_model.training_loss, residual_train_only.training_loss)
        self.assertEqual(
            score_graphsage(residual_model, self.graphs[2]),
            score_graphsage(residual_train_only, self.graphs[2]),
        )
        with self.assertRaisesRegex(ValueError, "residual_self_head"):
            replace(SMOKE_CONFIG, residual_self_head=1)

    def test_feature_only_control_is_edge_invariant_and_leakage_free(self):
        model = train_feature_only_control(
            self.graphs[:1], self.split, model_version="feature-only-fixture-v1", config=SMOKE_CONFIG,
        )
        graph = self.graphs[1]
        original = score_graphsage(model, graph)
        swapped = score_graphsage(model, replace(graph, forward_edge_index=graph.reverse_edge_index))
        empty = score_graphsage(model, replace(graph, transfers=(), forward_edge_index=((), ())))
        self.assertEqual(original, swapped)
        self.assertEqual(original, empty)
        self.assertEqual(len(original.rows[0].embedding), SMOKE_CONFIG.embedding_dim)

        train_only = replace(self.split, validation=SplitPartition(()), test=SplitPartition(()))
        without_held_out = train_feature_only_control(
            self.graphs[:1], train_only, model_version="feature-only-fixture-v1", config=SMOKE_CONFIG,
        )
        self.assertEqual(model.training_loss, without_held_out.training_loss)
        self.assertEqual(score_graphsage(model, self.graphs[2]), score_graphsage(without_held_out, self.graphs[2]))

    def test_scoring_rejects_earlier_or_incompatible_graphs(self):
        model = self.train()
        with self.assertRaisesRegex(ValueError, "precedes the training freeze"):
            score_graphsage(model, self.graphs[0])
        with self.assertRaisesRegex(ValueError, "match the dataset and currency"):
            score_graphsage(model, replace(self.graphs[1], currency="USD"))
        with self.assertRaisesRegex(ValueError, "Unsupported feature registry"):
            score_graphsage(model, replace(self.graphs[1], feature_version="unknown"))
