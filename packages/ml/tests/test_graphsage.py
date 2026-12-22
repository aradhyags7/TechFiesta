import math
import unittest
from dataclasses import replace

import torch

from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.models.graphsage import DirectedGraphSAGE
from stratum_ml.training.graphsage import (
    GraphSAGEConfig,
    InputStandardizer,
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

    def test_message_scaling_preserves_shared_init_and_zero_removes_edge_dependence(self):
        def make_net(**kwargs):
            with torch.random.fork_rng(devices=[]):
                torch.random.default_generator.manual_seed(SMOKE_CONFIG.seed)
                return DirectedGraphSAGE(24, SMOKE_CONFIG.hidden_channels, SMOKE_CONFIG.embedding_dim, **kwargs)

        default_net = make_net()
        explicit_one = make_net(message_scale=1.0)
        zero_net = make_net(message_scale=0.0)
        scaled_net = make_net(message_scale=0.25)
        gated_net = make_net(learnable_message_gates=True)

        base_state = {
            k: v for k, v in default_net.state_dict().items() if "gate_logit" not in k
        }
        for other in (explicit_one, zero_net, scaled_net, gated_net):
            other_state = {k: v for k, v in other.state_dict().items() if "gate_logit" not in k}
            self.assertEqual(base_state.keys(), other_state.keys())
            for key in base_state:
                self.assertTrue(torch.equal(base_state[key], other_state[key]), f"Mismatch in {key}")

        tensors = _graph_tensors(self.graphs[1], SMOKE_CONFIG)
        self.assertTrue(torch.equal(default_net(*tensors)[0], explicit_one(*tensors)[0]))
        self.assertTrue(torch.equal(default_net(*tensors)[1], explicit_one(*tensors)[1]))

        # Exact attenuation check on hidden layer.
        x, fwd, rev = tensors
        expected_hidden = default_net.hidden.root(x) + 0.25 * (
            default_net.hidden.incoming(x, fwd) + default_net.hidden.outgoing(x, rev)
        )
        self.assertTrue(torch.allclose(scaled_net.hidden(x, fwd, rev), expected_hidden, atol=1e-6))

        # Scale 0.0 must be completely invariant to edge changes.
        zero_model = self.train(config=replace(SMOKE_CONFIG, message_scale=0.0))
        graph = self.graphs[1]
        z_orig = score_graphsage(zero_model, graph)
        z_swap = score_graphsage(zero_model, replace(graph, forward_edge_index=graph.reverse_edge_index))
        z_empty = score_graphsage(zero_model, replace(graph, transfers=(), forward_edge_index=((), ())))
        self.assertEqual(z_orig, z_swap)
        self.assertEqual(z_orig, z_empty)

        # Fixed attenuation 0.25 remains edge-dependent and leakage-free.
        att_cfg = replace(SMOKE_CONFIG, message_scale=0.25)
        att_model = self.train(config=att_cfg)
        a_orig = score_graphsage(att_model, graph)
        a_swap = score_graphsage(att_model, replace(graph, forward_edge_index=graph.reverse_edge_index))
        self.assertNotEqual(a_orig.rows[0].embedding, a_swap.rows[0].embedding)
        train_only = replace(self.split, validation=SplitPartition(()), test=SplitPartition(()))
        self.assertEqual(att_model.training_loss, self.train(split=train_only, config=att_cfg).training_loss)

        with self.assertRaisesRegex(ValueError, "message_scale"):
            replace(SMOKE_CONFIG, message_scale=-0.1)
        with self.assertRaisesRegex(ValueError, "learnable_message_gates"):
            replace(SMOKE_CONFIG, learnable_message_gates=1)
        with self.assertRaisesRegex(ValueError, "must remain 1.0"):
            replace(SMOKE_CONFIG, learnable_message_gates=True, message_scale=0.25)

    def test_learnable_gates_init_at_010_update_stay_bounded_and_ignore_held_out(self):
        cfg = replace(SMOKE_CONFIG, learnable_message_gates=True)
        model = self.train(config=cfg)
        gates = model.network.gate_values()
        for layer_name in ("hidden", "encoder"):
            layer = getattr(model.network, layer_name)
            for attr, direction in (("incoming_gate_logit", "incoming"), ("outgoing_gate_logit", "outgoing")):
                param = getattr(layer, attr)
                self.assertIsNotNone(param.grad)
                self.assertGreater(param.grad.abs().item(), 0.0)
                val = gates[layer_name][direction]
                self.assertTrue(0.0 < val < 1.0)
                self.assertNotAlmostEqual(val, 0.10, places=5)

        graph = self.graphs[1]
        g_orig = score_graphsage(model, graph)
        g_swap = score_graphsage(model, replace(graph, forward_edge_index=graph.reverse_edge_index))
        self.assertNotEqual(g_orig.rows[0].embedding, g_swap.rows[0].embedding)

        train_only = replace(self.split, validation=SplitPartition(()), test=SplitPartition(()))
        without_held_out = self.train(split=train_only, config=cfg)
        self.assertEqual(model.training_loss, without_held_out.training_loss)
        self.assertEqual(model.network.gate_values(), without_held_out.network.gate_values())

        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(cfg.seed)
            fresh = DirectedGraphSAGE(24, cfg.hidden_channels, cfg.embedding_dim, learnable_message_gates=True)
        for layer_name in ("hidden", "encoder"):
            for direction in ("incoming", "outgoing"):
                self.assertAlmostEqual(fresh.gate_values()[layer_name][direction], 0.10, places=6)

    def test_input_standardization_is_train_only_safe_and_serializable(self):
        base_model = self.train(config=SMOKE_CONFIG)
        self.assertIsNone(base_model.input_standardizer)

        std_cfg = replace(SMOKE_CONFIG, standardize_inputs=True)
        std_model = self.train(config=std_cfg)
        std = std_model.input_standardizer
        self.assertIsNotNone(std)
        self.assertEqual(std.sample_count, 2)  # 1 pos + 1 neg confirmed in fixture train

        # Validation/test changes cannot affect fitted statistics, loss, or hash.
        train_only = replace(self.split, validation=SplitPartition(()), test=SplitPartition(()))
        train_only_model = self.train(split=train_only, config=std_cfg)
        self.assertEqual(std.to_dict(), train_only_model.input_standardizer.to_dict())
        self.assertEqual(std.sha256(), train_only_model.input_standardizer.sha256())
        self.assertEqual(std_model.training_loss, train_only_model.training_loss)

        # Constant channels have mean=0, std=0, active_mask=False, and stay exact 0.0.
        x_val, fwd, rev = _graph_tensors(self.graphs[1], std_cfg, std)
        self.assertTrue(torch.isfinite(x_val).all())
        for j, active in enumerate(std.active_mask):
            if not active:
                self.assertEqual(std.mean[j], 0.0)
                self.assertEqual(std.std[j], 0.0)
                self.assertTrue(torch.equal(x_val[:, j], torch.zeros_like(x_val[:, j])))
        # Missing entries in active channels stay exact 0.0; missingness flags preserved.
        raw_x, raw_fwd, raw_rev = _graph_tensors(self.graphs[1], SMOKE_CONFIG)
        self.assertTrue(torch.equal(x_val[:, 12:], raw_x[:, 12:]))
        self.assertTrue(torch.equal(fwd, raw_fwd))
        self.assertTrue(torch.equal(rev, raw_rev))
        self.assertTrue((x_val[:, :12][raw_x[:, 12:] == 1.0] == 0.0).all())

        # Serialization round-trip preserves exact transformation and SHA-256.
        reloaded = InputStandardizer.from_dict(std.to_dict())
        self.assertEqual(reloaded.sha256(), std.sha256())
        x_reloaded, _, _ = _graph_tensors(self.graphs[1], std_cfg, reloaded)
        self.assertTrue(torch.equal(x_val, x_reloaded))

        # Independent scoring uses training-fitted statistics (not test batch stats).
        scored_orig = score_graphsage(std_model, self.graphs[1])
        scored_reloaded = score_graphsage(replace(std_model, input_standardizer=reloaded), self.graphs[1])
        self.assertEqual(scored_orig, scored_reloaded)

        with self.assertRaisesRegex(ValueError, "standardize_inputs"):
            replace(SMOKE_CONFIG, standardize_inputs=1)

    def test_scoring_rejects_earlier_or_incompatible_graphs(self):
        model = self.train()
        with self.assertRaisesRegex(ValueError, "precedes the training freeze"):
            score_graphsage(model, self.graphs[0])
        with self.assertRaisesRegex(ValueError, "match the dataset and currency"):
            score_graphsage(model, replace(self.graphs[1], currency="USD"))
        with self.assertRaisesRegex(ValueError, "Unsupported feature registry"):
            score_graphsage(model, replace(self.graphs[1], feature_version="unknown"))
