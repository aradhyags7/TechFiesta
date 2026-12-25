"""Offline reproducible trainer for the ``sim-live-demo`` GraphSAGE checkpoint.

Uses ``stratum_simulation.scenarios.generate_scenario`` strictly for offline
training on synthetic data with ``dataset_id="sim-live-demo"`` and ``currency="USD"``.
GroundTruth labels are used ONLY during training and never exposed to inference.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import datetime as dt
import json
import os
import pathlib
from typing import Any

import torch

from stratum_ml.features import FEATURE_VERSION, build_account_features
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.graphs.snapshot import TransactionSnapshot, Transfer
from stratum_ml.training.split import (
    AccountLabel,
    ChronologicalSplit,
    SplitBoundaries,
    SplitExample,
    SplitPartition,
)
from stratum_ml.training.graphsage import GraphSAGEConfig, score_graphsage, train_graphsage
from stratum_simulation.scenarios import generate_scenario
from stratum_worker.pipeline.ml_adapter import load_graphsage_checkpoint


def default_output_path() -> pathlib.Path:
    base = pathlib.Path(os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home())) / "STRATUM" / "models"
    return base / "sim-live-demo-graphsage-v1.pt"


def _build_snapshot_and_graph(
    *,
    dataset_id: str,
    snapshot_id: str,
    scenario_id: str,
    seed: int,
    account_count: int,
    event_count: int,
    start_time: dt.datetime,
    currency: str,
) -> tuple[Any, set[str]]:
    txs, truth = generate_scenario(
        scenario_id,
        dataset_id=dataset_id,
        seed=seed,
        account_count=account_count,
        event_count=event_count,
        start_time=start_time,
        currency=currency,
    )
    transfers = tuple(
        Transfer(
            transaction_id=tx["transaction_id"],
            source_account_id=tx["source_account_id"],
            destination_account_id=tx["destination_account_id"],
            amount_minor=int(tx["amount_minor"]),
            currency=tx["currency"],
            timestamp=tx["timestamp"],
            channel=tx.get("channel"),
        )
        for tx in txs
    )
    as_of = max((t.timestamp for t in transfers), default=start_time.strftime("%Y-%m-%dT%H:%M:%SZ"))
    account_ids = sorted(
        {t.source_account_id for t in transfers} | {t.destination_account_id for t in transfers}
    )
    tx_snapshot = TransactionSnapshot(
        dataset_id=dataset_id,
        snapshot_id=snapshot_id,
        as_of=as_of,
        transfers=transfers,
    )
    features = build_account_features(tx_snapshot, currency=currency, account_ids=account_ids)
    graph = build_account_graph(tx_snapshot, features)

    truth_tx_ids = set(truth.get("transaction_ids", []))
    positive_accounts: set[str] = set()
    for t in transfers:
        if t.transaction_id in truth_tx_ids:
            positive_accounts.add(t.source_account_id)
            positive_accounts.add(t.destination_account_id)
    return graph, positive_accounts


def train_and_save(
    output_path: pathlib.Path,
    *,
    dataset_id: str = "sim-live-demo",
    currency: str = "USD",
    model_version: str = "sim-live-demo-graphsage-v1",
    train_seed: int = 101,
    eval_seed: int = 202,
    epochs: int = 40,
) -> dict[str, Any]:
    t0 = dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
    t1 = dt.datetime(2026, 1, 10, 0, 0, 0, tzinfo=dt.timezone.utc)
    t_eval = dt.datetime(2026, 1, 20, 0, 0, 0, tzinfo=dt.timezone.utc)

    g1, pos1 = _build_snapshot_and_graph(
        dataset_id=dataset_id,
        snapshot_id="train-snap-1",
        scenario_id="fan-in",
        seed=train_seed,
        account_count=20,
        event_count=40,
        start_time=t0,
        currency=currency,
    )
    g2, pos2 = _build_snapshot_and_graph(
        dataset_id=dataset_id,
        snapshot_id="train-snap-2",
        scenario_id="fan-in",
        seed=train_seed + 1,
        account_count=20,
        event_count=40,
        start_time=t1,
        currency=currency,
    )
    g_eval, _pos_eval = _build_snapshot_and_graph(
        dataset_id=dataset_id,
        snapshot_id="eval-snap-1",
        scenario_id="fan-in",
        seed=eval_seed,
        account_count=16,
        event_count=28,
        start_time=t_eval,
        currency=currency,
    )

    examples = []
    for graph, pos in ((g1, pos1), (g2, pos2)):
        for row in graph.account_rows:
            status = "confirmed_positive" if row.account_id in pos else "confirmed_negative"
            examples.append(
                SplitExample(
                    snapshot_id=graph.snapshot_id,
                    as_of=graph.as_of,
                    features=row,
                    label=AccountLabel(
                        dataset_id=dataset_id,
                        snapshot_id=graph.snapshot_id,
                        account_id=row.account_id,
                        available_at=graph.as_of,
                        status=status,
                    ),
                )
            )

    train_set = SplitPartition(examples=tuple(examples))
    empty_set = SplitPartition(examples=())
    boundaries = SplitBoundaries(
        validation_start=t_eval.strftime("%Y-%m-%dT%H:%M:%SZ"),
        test_start=(t_eval + dt.timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        evaluation_end=(t_eval + dt.timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    split = ChronologicalSplit(
        dataset_id=dataset_id,
        currency=currency,
        feature_version=FEATURE_VERSION,
        boundaries=boundaries,
        train=train_set,
        validation=empty_set,
        test=empty_set,
    )
    config = GraphSAGEConfig(
        hidden_channels=16,
        embedding_dim=8,
        epochs=epochs,
        seed=train_seed,
    )
    model = train_graphsage(
        (g1, g2),
        split,
        model_version=model_version,
        config=config,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model_version": model.model_version,
        "dataset_id": model.dataset_id,
        "currency": model.currency,
        "feature_version": model.feature_version,
        "training_label_cutoff": model.training_label_cutoff,
        "training_positives": model.training_positives,
        "training_negatives": model.training_negatives,
        "training_loss": list(model.training_loss),
        "config": asdict(model.config),
        "input_standardizer": asdict(model.input_standardizer) if model.input_standardizer is not None else None,
        "state_dict": model.network.state_dict(),
    }
    torch.save(payload, output_path)

    metadata = {
        "model_version": model.model_version,
        "dataset_id": model.dataset_id,
        "currency": model.currency,
        "feature_version": model.feature_version,
        "training_label_cutoff": model.training_label_cutoff,
        "train_seed": train_seed,
        "eval_seed": eval_seed,
        "training_positives": model.training_positives,
        "training_negatives": model.training_negatives,
        "final_loss": float(model.training_loss[-1]) if model.training_loss else None,
        "config": asdict(model.config),
    }
    meta_path = output_path.with_suffix(".json")
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    # Verify reload and scoring on the held-out eval seed graph.
    reloaded = load_graphsage_checkpoint(output_path)
    batch = score_graphsage(reloaded, g_eval)
    metadata["eval_score_count"] = len(batch.rows)
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description="Train reproducible sim-live-demo GraphSAGE checkpoint")
    parser.add_argument("--output", type=pathlib.Path, default=default_output_path())
    args = parser.parse_args()
    meta = train_and_save(args.output)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
