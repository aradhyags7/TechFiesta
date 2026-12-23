"""Train and score GraphSAGE on chronologically separated account graphs."""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import json
from math import isfinite

import torch
from torch import Tensor
from torch.nn.functional import binary_cross_entropy_with_logits

from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION
from stratum_ml.graphs.account_graph import AccountGraph
from stratum_ml.graphs.snapshot import utc_timestamp_key
from stratum_ml.models.graphsage import DirectedGraphSAGE, FeatureOnlyMLP
from stratum_ml.training.split import ChronologicalSplit


@dataclass(frozen=True, slots=True)
class GraphSAGEConfig:
    hidden_channels: int = 16
    embedding_dim: int = 8
    epochs: int = 40
    learning_rate: float = 0.01
    seed: int = 42
    positive_class_weight: float = 1.0
    message_history_days: int | None = None
    distinct_counterparties: bool = False
    focal_gamma: float = 0.0
    residual_self_head: bool = False
    message_scale: float = 1.0
    learnable_message_gates: bool = False
    standardize_inputs: bool = False

    def __post_init__(self) -> None:
        for name in ("hidden_channels", "embedding_dim", "epochs"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not isfinite(self.learning_rate) or self.learning_rate <= 0:
            raise ValueError("learning_rate must be finite and positive")
        if type(self.seed) is not int or not 0 <= self.seed < 2**64:
            raise ValueError("seed must be an unsigned 64-bit integer")
        if not isfinite(self.positive_class_weight) or self.positive_class_weight <= 0:
            raise ValueError("positive_class_weight must be finite and positive")
        if not isfinite(self.focal_gamma) or self.focal_gamma < 0:
            raise ValueError("focal_gamma must be finite and nonnegative")
        if type(self.distinct_counterparties) is not bool:
            raise ValueError("distinct_counterparties must be a boolean")
        if type(self.residual_self_head) is not bool:
            raise ValueError("residual_self_head must be a boolean")
        if not isfinite(self.message_scale) or self.message_scale < 0:
            raise ValueError("message_scale must be finite and nonnegative")
        if type(self.learnable_message_gates) is not bool:
            raise ValueError("learnable_message_gates must be a boolean")
        if type(self.standardize_inputs) is not bool:
            raise ValueError("standardize_inputs must be a boolean")
        if self.learnable_message_gates and self.message_scale != 1.0:
            raise ValueError("message_scale must remain 1.0 when learnable_message_gates is enabled")
        if self.message_history_days is not None and (type(self.message_history_days) is not int
                                                       or self.message_history_days < 1):
            raise ValueError("message_history_days must be a positive integer when supplied")


@dataclass(frozen=True, slots=True)
class InputStandardizer:
    """Training-only per-channel z-score standardizer for log1p feature channels."""

    mean: tuple[float, ...]
    std: tuple[float, ...]
    active_mask: tuple[bool, ...]
    sample_count: int

    def __post_init__(self) -> None:
        expected = len(FEATURE_NAMES)
        if not (len(self.mean) == len(self.std) == len(self.active_mask) == expected):
            raise ValueError(f"InputStandardizer requires {expected} feature channels")
        if type(self.sample_count) is not int or self.sample_count < 1:
            raise ValueError("sample_count must be a positive integer")
        for m, s, active in zip(self.mean, self.std, self.active_mask, strict=True):
            if not isfinite(m) or not isfinite(s) or s < 0.0:
                raise ValueError("InputStandardizer statistics must be finite with nonnegative std")
            if active and s == 0.0:
                raise ValueError("Active channel cannot have zero std")
            if not active and (m != 0.0 or s != 0.0):
                raise ValueError("Inactive channel must have zero mean and zero std")

    def apply(self, log_values: Tensor, missing: Tensor) -> Tensor:
        mean_t = torch.tensor(self.mean, dtype=torch.float32, device=log_values.device)
        std_t = torch.tensor(self.std, dtype=torch.float32, device=log_values.device)
        active_t = torch.tensor(self.active_mask, dtype=torch.bool, device=log_values.device)
        safe_std = torch.where(active_t, std_t, torch.ones_like(std_t))
        scaled = (log_values - mean_t) / safe_std
        zeroed = torch.zeros_like(log_values)
        out = torch.where(active_t & (missing == 0.0), scaled, zeroed)
        if not torch.isfinite(out).all():
            raise ValueError("InputStandardizer produced non-finite values")
        return out

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_names": list(FEATURE_NAMES),
            "sample_count": self.sample_count,
            "mean": list(self.mean),
            "std": list(self.std),
            "active_mask": list(self.active_mask),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> "InputStandardizer":
        if tuple(payload["feature_names"]) != FEATURE_NAMES:
            raise ValueError("Serialized InputStandardizer feature names do not match FEATURE_NAMES")
        return cls(
            mean=tuple(float(v) for v in payload["mean"]),
            std=tuple(float(v) for v in payload["std"]),
            active_mask=tuple(bool(v) for v in payload["active_mask"]),
            sample_count=int(payload["sample_count"]),
        )

    def sha256(self) -> str:
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class GraphSAGEModel:
    network: DirectedGraphSAGE
    model_version: str
    dataset_id: str
    currency: str
    feature_version: str
    training_label_cutoff: str
    training_positives: int
    training_negatives: int
    training_loss: tuple[float, ...]
    config: GraphSAGEConfig
    input_standardizer: InputStandardizer | None = None


@dataclass(frozen=True, slots=True)
class GraphSAGEAccountScore:
    account_id: str
    score: float
    embedding: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class GraphSAGEScoreBatch:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    model_version: str
    rows: tuple[GraphSAGEAccountScore, ...]


GraphTensors = tuple[Tensor, Tensor, Tensor]


@dataclass(frozen=True, slots=True)
class _LabeledGraph:
    inputs: GraphTensors
    node_indices: Tensor
    targets: Tensor

    def loss(self, model: DirectedGraphSAGE, positive_weight: Tensor | None, gamma: float) -> Tensor:
        logits, _ = model(*self.inputs)
        logits = logits[self.node_indices]
        if gamma == 0:
            return binary_cross_entropy_with_logits(logits, self.targets, pos_weight=positive_weight, reduction="sum")
        losses = binary_cross_entropy_with_logits(logits, self.targets, pos_weight=positive_weight, reduction="none")
        error_probability = (logits * (1 - 2 * self.targets)).sigmoid()
        return (losses * error_probability.pow(gamma)).sum()


def _graph_tensors(
    graph: AccountGraph,
    config: GraphSAGEConfig,
    standardizer: InputStandardizer | None = None,
) -> GraphTensors:
    values = torch.tensor(graph.node_values, dtype=torch.float32)
    if not torch.isfinite(values).all() or (values < 0).any():
        raise ValueError("GraphSAGE v1 requires finite nonnegative feature values")
    missing = torch.tensor(graph.missing_mask, dtype=torch.float32)
    log_values = values.log1p()
    if standardizer is not None:
        log_values = standardizer.apply(log_values, missing)
    sources, destinations = graph.forward_edge_index
    if config.message_history_days is not None:
        cutoff, fraction = utc_timestamp_key(graph.as_of)
        if config.message_history_days < cutoff.toordinal():
            start = cutoff - timedelta(days=config.message_history_days), fraction
            first = bisect_right(graph.transfers, start, key=lambda transfer: utc_timestamp_key(transfer.timestamp))
            sources, destinations = sources[first:], destinations[first:]
    if config.distinct_counterparties:
        pairs = dict.fromkeys(zip(sources, destinations, strict=True))
        sources = tuple(source for source, _ in pairs)
        destinations = tuple(destination for _, destination in pairs)
    return (
        torch.cat((log_values, missing), dim=1),
        torch.tensor((sources, destinations), dtype=torch.long),
        torch.tensor((destinations, sources), dtype=torch.long),
    )


def fit_input_standardizer(labeled_graphs: Iterable[_LabeledGraph]) -> InputStandardizer:
    """Fit per-channel mean/std strictly from observed confirmed training rows."""
    n_feat = len(FEATURE_NAMES)
    log_chunks = []
    miss_chunks = []
    for lg in labeled_graphs:
        x = lg.inputs[0][lg.node_indices]
        log_chunks.append(x[:, :n_feat].to(dtype=torch.float64))
        miss_chunks.append(x[:, n_feat:].to(dtype=torch.float64))
    log_all = torch.cat(log_chunks, dim=0)
    miss_all = torch.cat(miss_chunks, dim=0)
    means, stds, actives = [], [], []
    for j in range(n_feat):
        observed = log_all[miss_all[:, j] == 0.0, j]
        if observed.numel() == 0:
            means.append(0.0)
            stds.append(0.0)
            actives.append(False)
            continue
        m = float(observed.mean().item())
        s = float(observed.std(unbiased=False).item())
        if not isfinite(m) or not isfinite(s) or s == 0.0:
            means.append(0.0)
            stds.append(0.0)
            actives.append(False)
        else:
            means.append(m)
            stds.append(s)
            actives.append(True)
    return InputStandardizer(
        mean=tuple(means),
        std=tuple(stds),
        active_mask=tuple(actives),
        sample_count=int(log_all.shape[0]),
    )


def _validate_graph(graph: AccountGraph, dataset_id: str, currency: str, feature_version: str) -> None:
    if graph.dataset_id != dataset_id or graph.currency != currency:
        raise ValueError("Graph must match the dataset and currency")
    if graph.feature_version != feature_version or graph.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {graph.feature_version!r}")


def _train_network(
    graphs: Iterable[AccountGraph],
    split: ChronologicalSplit,
    *,
    model_version: str,
    config: GraphSAGEConfig,
    build_network,
) -> GraphSAGEModel:
    """Fit a node-scoring network using confirmed training targets and their historical graphs."""
    if split.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {split.feature_version!r}")
    if not model_version.strip():
        raise ValueError("A model version is required")

    supervised = split.train.supervised_examples
    targets = [example.target for example in supervised]
    if set(targets) != {0, 1}:
        raise ValueError("GraphSAGE training requires confirmed positive and negative examples")
    positives, negatives = targets.count(1), targets.count(0)
    total_weight = negatives + positives * config.positive_class_weight
    positive_weight = None
    if config.positive_class_weight != 1.0:
        positive_weight = torch.tensor(config.positive_class_weight, dtype=torch.float32)

    freeze = utc_timestamp_key(split.boundaries.validation_start)
    training_graphs = {}
    for graph in graphs:
        _validate_graph(graph, split.dataset_id, split.currency, split.feature_version)
        if utc_timestamp_key(graph.as_of) >= freeze:
            raise ValueError(f"Graph {graph.snapshot_id!r} is at or after the training freeze")
        if graph.snapshot_id in training_graphs:
            raise ValueError(f"Duplicate training graph: {graph.snapshot_id!r}")
        training_graphs[graph.snapshot_id] = graph

    examples_by_snapshot = defaultdict(list)
    for example in supervised:
        examples_by_snapshot[example.snapshot_id].append(example)

    labeled_graphs = []
    for snapshot_id, examples in examples_by_snapshot.items():
        graph = training_graphs.get(snapshot_id)
        if graph is None:
            raise ValueError(f"Missing training graph for snapshot {snapshot_id!r}")
        cutoff = utc_timestamp_key(graph.as_of)
        indices = {row.account_id: index for index, row in enumerate(graph.account_rows)}
        node_indices = []
        for example in examples:
            account_id = example.features.account_id
            index = indices.get(account_id)
            if (
                index is None
                or graph.account_rows[index] != example.features
                or utc_timestamp_key(example.as_of) != cutoff
            ):
                raise ValueError(f"Graph features do not match training row {account_id!r} in snapshot {snapshot_id!r}")
            node_indices.append(index)

        labeled_graphs.append(_LabeledGraph(
            inputs=_graph_tensors(graph, config),
            node_indices=torch.tensor(node_indices, dtype=torch.long),
            targets=torch.tensor([example.target for example in examples], dtype=torch.float32),
        ))

    standardizer: InputStandardizer | None = None
    if config.standardize_inputs:
        standardizer = fit_input_standardizer(labeled_graphs)
        n_feat = len(FEATURE_NAMES)
        standardized_graphs = []
        for lg in labeled_graphs:
            x, fwd, rev = lg.inputs
            scaled = standardizer.apply(x[:, :n_feat], x[:, n_feat:])
            standardized_graphs.append(_LabeledGraph(
                inputs=(torch.cat((scaled, x[:, n_feat:]), dim=1), fwd, rev),
                node_indices=lg.node_indices,
                targets=lg.targets,
            ))
        labeled_graphs = standardized_graphs

    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(config.seed)
        network = build_network(2 * len(FEATURE_NAMES), config)

    optimizer = torch.optim.Adam(network.parameters(), lr=config.learning_rate)
    training_loss = []
    network.train()
    for _ in range(config.epochs):
        optimizer.zero_grad()
        epoch_loss = 0.0
        for labeled_graph in labeled_graphs:
            loss = labeled_graph.loss(network, positive_weight, config.focal_gamma) / total_weight
            if not torch.isfinite(loss):
                raise ValueError("GraphSAGE training produced a non-finite loss")
            epoch_loss += loss.item()
            loss.backward()
        optimizer.step()
        training_loss.append(epoch_loss)

    network.eval()
    with torch.no_grad():
        final_loss = sum(
            labeled_graph.loss(network, positive_weight, config.focal_gamma).item() for labeled_graph in labeled_graphs
        ) / total_weight
    if not isfinite(final_loss):
        raise ValueError("GraphSAGE training produced a non-finite final loss")
    training_loss.append(final_loss)

    return GraphSAGEModel(
        network=network,
        model_version=model_version,
        dataset_id=split.dataset_id,
        currency=split.currency,
        feature_version=split.feature_version,
        training_label_cutoff=split.boundaries.validation_start,
        training_positives=positives,
        training_negatives=negatives,
        training_loss=tuple(training_loss),
        config=config,
        input_standardizer=standardizer,
    )


def train_graphsage(
    graphs: Iterable[AccountGraph],
    split: ChronologicalSplit,
    *,
    model_version: str,
    config: GraphSAGEConfig = GraphSAGEConfig(),
) -> GraphSAGEModel:
    """Fit using confirmed training targets and their complete historical graphs."""
    return _train_network(
        graphs,
        split,
        model_version=model_version,
        config=config,
        build_network=lambda in_channels, cfg: DirectedGraphSAGE(
            in_channels,
            cfg.hidden_channels,
            cfg.embedding_dim,
            residual_self_head=cfg.residual_self_head,
            message_scale=cfg.message_scale,
            learnable_message_gates=cfg.learnable_message_gates,
        ),
    )


def train_feature_only_control(
    graphs: Iterable[AccountGraph],
    split: ChronologicalSplit,
    *,
    model_version: str,
    config: GraphSAGEConfig = GraphSAGEConfig(),
) -> GraphSAGEModel:
    """Fit the diagnostic-only feature MLP without message passing."""
    return _train_network(
        graphs,
        split,
        model_version=model_version,
        config=config,
        build_network=lambda in_channels, cfg: FeatureOnlyMLP(
            in_channels,
            cfg.hidden_channels,
            cfg.embedding_dim,
        ),
    )


def score_graphsage(model: GraphSAGEModel, graph: AccountGraph) -> GraphSAGEScoreBatch:
    """Return one score and embedding per account at or after the model freeze."""
    _validate_graph(graph, model.dataset_id, model.currency, model.feature_version)
    if utc_timestamp_key(graph.as_of) < utc_timestamp_key(model.training_label_cutoff):
        raise ValueError("Scoring cutoff precedes the training freeze")

    rows = ()
    if graph.account_rows:
        with torch.inference_mode():
            logits, embeddings = model.network(*_graph_tensors(graph, model.config, model.input_standardizer))
            if not torch.isfinite(logits).all() or not torch.isfinite(embeddings).all():
                raise ValueError("GraphSAGE produced non-finite predictions")
            scores = logits.sigmoid().tolist()
            vectors = embeddings.tolist()
        rows = tuple(
            GraphSAGEAccountScore(account_id, score, tuple(vector))
            for account_id, score, vector in zip(graph.account_ids, scores, vectors, strict=True)
        )

    return GraphSAGEScoreBatch(
        dataset_id=graph.dataset_id,
        snapshot_id=graph.snapshot_id,
        as_of=graph.as_of,
        currency=graph.currency,
        feature_version=graph.feature_version,
        model_version=model.model_version,
        rows=rows,
    )
