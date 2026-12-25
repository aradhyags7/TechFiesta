"""Run the supervised tabular and graph comparison on one chronological cohort."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import math

from stratum_ml.baselines.lightgbm import LightGBMConfig, score_lightgbm, train_lightgbm
from stratum_ml.evaluation.preflight import SplitCoverage, summarize_split_coverage
from stratum_ml.evaluation.ranking import RankingMetrics, evaluate_test_ranking
from stratum_ml.features import AccountFeatureBatch
from stratum_ml.graphs.account_graph import AccountGraph, build_account_graph
from stratum_ml.graphs.snapshot import TransactionSnapshot, utc_timestamp_key
from stratum_ml.training.graphsage import GraphSAGEConfig, score_graphsage, train_graphsage
from stratum_ml.training.split import AccountLabel, SplitBoundaries, build_chronological_split


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    dataset_version: str
    coverage: SplitCoverage
    lightgbm_config: LightGBMConfig
    graphsage_config: GraphSAGEConfig
    lightgbm: RankingMetrics
    graphsage: RankingMetrics
    graphsage_training_loss: tuple[float, ...]


def run_account_benchmark(
    inputs: Iterable[tuple[TransactionSnapshot, AccountFeatureBatch]],
    labels: Iterable[AccountLabel],
    *,
    dataset_version: str,
    boundaries: SplitBoundaries,
    review_budget: int,
    lightgbm_version: str,
    graphsage_version: str,
    lightgbm_config: LightGBMConfig = LightGBMConfig(),
    graphsage_config: GraphSAGEConfig = GraphSAGEConfig(),
) -> BenchmarkReport:
    """Fit fixed model configurations on train and score every test observation.

    The caller supplies approved point-in-time inputs and keeps the manifest
    and label provenance in the local run record. Validation enters the
    coverage report only. The report contains aggregate counts and metrics.
    """
    snapshots = {}
    batches = {}
    for snapshot, batch in inputs:
        if (
            snapshot.dataset_id != batch.dataset_id
            or snapshot.snapshot_id != batch.snapshot_id
            or utc_timestamp_key(snapshot.as_of) != utc_timestamp_key(batch.as_of)
        ):
            raise ValueError("Benchmark features must match the snapshot dataset, ID, and cutoff")
        if batch.snapshot_id in batches:
            raise ValueError(f"Duplicate benchmark snapshot: {batch.snapshot_id!r}")
        snapshots[batch.snapshot_id] = snapshot
        batches[batch.snapshot_id] = batch

    return run_graph_benchmark(
        batches.values(), labels, lambda batch: build_account_graph(snapshots[batch.snapshot_id], batch),
        dataset_version=dataset_version, boundaries=boundaries, review_budget=review_budget,
        lightgbm_version=lightgbm_version, graphsage_version=graphsage_version,
        lightgbm_config=lightgbm_config, graphsage_config=graphsage_config,
    )


def run_graph_benchmark(
    feature_batches: Iterable[AccountFeatureBatch],
    labels: Iterable[AccountLabel],
    load_graph: Callable[[AccountFeatureBatch], AccountGraph],
    *,
    dataset_version: str,
    boundaries: SplitBoundaries,
    review_budget: int,
    lightgbm_version: str,
    graphsage_version: str,
    lightgbm_config: LightGBMConfig = LightGBMConfig(),
    graphsage_config: GraphSAGEConfig = GraphSAGEConfig(),
) -> BenchmarkReport:
    """Load matching historical graphs in order, with one held-out graph resident at a time."""
    if not dataset_version.strip():
        raise ValueError("A dataset version is required")
    if type(review_budget) is not int or review_budget < 1:
        raise ValueError("Review budget must be a positive integer")
    if not lightgbm_version.strip() or not graphsage_version.strip():
        raise ValueError("A model version is required for each benchmark model")
    batches = {}
    for batch in feature_batches:
        if batch.snapshot_id in batches:
            raise ValueError(f"Duplicate benchmark snapshot: {batch.snapshot_id!r}")
        batches[batch.snapshot_id] = batch

    split = build_chronological_split(batches.values(), labels, boundaries=boundaries)
    coverage = summarize_split_coverage(split)
    if not coverage.train.has_both_classes:
        raise ValueError("Benchmark training requires confirmed positive and negative examples")
    if not coverage.test.rows:
        raise ValueError("The chronological test partition is empty")

    train_ids = dict.fromkeys(example.snapshot_id for example in split.train.supervised_examples)
    test_ids = dict.fromkeys(example.snapshot_id for example in split.test.examples)

    def checked_graph(snapshot_id):
        batch = batches[snapshot_id]
        graph = load_graph(batch)
        if (graph.snapshot_id != batch.snapshot_id or graph.dataset_id != batch.dataset_id
                or graph.currency != batch.currency or graph.feature_version != batch.feature_version
                or utc_timestamp_key(graph.as_of) != utc_timestamp_key(batch.as_of)
                or graph.account_rows != tuple(sorted(batch.rows, key=lambda row: row.account_id))):
            raise ValueError(f"Graph does not match features for benchmark snapshot {snapshot_id!r}")
        return graph

    lightgbm = train_lightgbm(split, model_version=lightgbm_version, config=lightgbm_config)
    graphsage = train_graphsage((checked_graph(snapshot_id) for snapshot_id in train_ids), split,
                                model_version=graphsage_version, config=graphsage_config)
    return BenchmarkReport(
        dataset_version=dataset_version,
        coverage=coverage,
        lightgbm_config=lightgbm.config,
        graphsage_config=graphsage.config,
        lightgbm=evaluate_test_ranking(
            split, (score_lightgbm(lightgbm, batches[snapshot_id]) for snapshot_id in test_ids),
            review_budget=review_budget,
        ),
        graphsage=evaluate_test_ranking(
            split, (score_graphsage(graphsage, checked_graph(snapshot_id)) for snapshot_id in test_ids),
            review_budget=review_budget,
        ),
        graphsage_training_loss=graphsage.training_loss,
    )


def build_h016_benchmark_record(
    *,
    benchmark_id: str,
    dataset_id: str,
    split: str,
    model: str,
    model_version: str,
    metric: str,
    value: float,
    runs: int = 1,
    baseline: str | None = None,
    synthetic: bool = True,
    schema_version: str = "1.0.0",
) -> dict[str, str | float | int | bool]:
    """Serialize one aggregate ML benchmark metric matching the H-016 handoff shape."""
    for field_name, field_value in (
        ("schema_version", schema_version),
        ("benchmark_id", benchmark_id),
        ("dataset_id", dataset_id),
        ("split", split),
        ("model", model),
        ("model_version", model_version),
        ("metric", metric),
    ):
        if not isinstance(field_value, str) or not field_value.strip():
            raise ValueError(f"{field_name} must be a non-empty string")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError("value must be a finite number")
    if type(runs) is not int or runs < 1:
        raise ValueError("runs must be a positive integer")
    if baseline is not None and (not isinstance(baseline, str) or not baseline.strip()):
        raise ValueError("baseline must be a non-empty string when provided")

    record: dict[str, str | float | int | bool] = {
        "schema_version": schema_version.strip(),
        "benchmark_id": benchmark_id.strip(),
        "dataset_id": dataset_id.strip(),
        "split": split.strip(),
        "model": model.strip(),
        "model_version": model_version.strip(),
        "metric": metric.strip(),
        "value": float(value),
        "runs": runs,
        "synthetic": bool(synthetic),
    }
    if baseline is not None:
        record["baseline"] = baseline.strip()
    return record
