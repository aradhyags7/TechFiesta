"""Thin DatasetLoader adapter wrapping stratum_simulation.scenarios.generate_scenario.

Intentionally discards GroundTruth immediately after generation so truth labels
never reach ML inference, AFCE, or intelligence adapters.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .adapters import DatasetLoader, LoadedSnapshot


def _to_tx_dict(tx: Any, *, dataset_id: str) -> dict[str, Any]:
    if isinstance(tx, dict):
        out = dict(tx)
        out.setdefault("schema_version", "1.0.0")
        out.setdefault("dataset_id", dataset_id)
        return out
    if hasattr(tx, "model_dump"):
        return dict(tx.model_dump(exclude_none=True))
    ts = getattr(tx, "timestamp")
    ts_str = ts.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if hasattr(ts, "astimezone") else str(ts)
    item: dict[str, Any] = {
        "schema_version": str(getattr(tx, "schema_version", "1.0.0")),
        "dataset_id": str(getattr(tx, "dataset_id", dataset_id)),
        "transaction_id": str(getattr(tx, "transaction_id")),
        "source_account_id": str(getattr(tx, "source_account_id")),
        "destination_account_id": str(getattr(tx, "destination_account_id")),
        "amount_minor": int(getattr(tx, "amount_minor")),
        "currency": str(getattr(tx, "currency")),
        "timestamp": ts_str,
    }
    channel = getattr(tx, "channel", None)
    if channel:
        item["channel"] = str(channel)
    return item


class SimulationDatasetLoader(DatasetLoader):
    """Generates reproducible synthetic transactions into a canonical LoadedSnapshot."""

    def __init__(
        self,
        *,
        scenario_id: str = "multi-layer-chain",
        seed: int = 42,
        account_count: int = 12,
        event_count: int = 20,
        start_time: dt.datetime | None = None,
        currency: str = "USD",
    ) -> None:
        self._scenario_id = scenario_id
        self._seed = seed
        self._account_count = account_count
        self._event_count = event_count
        self._start_time = start_time or dt.datetime(2026, 1, 21, 0, 0, 0, tzinfo=dt.timezone.utc)
        self._currency = currency

    def load(
        self,
        *,
        dataset_id: str,
        dataset_version: str,
        snapshot_id: str,
        scenario_id: str | None = None,
        seed: int | None = None,
        account_count: int | None = None,
        event_count: int | None = None,
        start_time: dt.datetime | str | None = None,
    ) -> LoadedSnapshot:
        from stratum_simulation.scenarios import generate_scenario

        effective_scenario = self._scenario_id if scenario_id is None else scenario_id
        effective_seed = self._seed if seed is None else seed
        effective_account_count = self._account_count if account_count is None else account_count
        effective_event_count = self._event_count if event_count is None else event_count
        if start_time is None:
            effective_start_time = self._start_time
        elif isinstance(start_time, str):
            effective_start_time = dt.datetime.fromisoformat(start_time.replace("Z", "+00:00"))
        else:
            effective_start_time = start_time

        # Intentionally discard GroundTruth (_truth) for strict truth-label isolation.
        txs, _truth = generate_scenario(
            effective_scenario,
            dataset_id=dataset_id,
            seed=effective_seed,
            account_count=effective_account_count,
            event_count=effective_event_count,
            start_time=effective_start_time,
            currency=self._currency,
        )
        batch = []
        for tx in txs:
            item = _to_tx_dict(tx, dataset_id=dataset_id)
            item["transaction_id"] = f"{snapshot_id}-{item['transaction_id']}"
            batch.append(item)
        account_ids = sorted(
            {tx["source_account_id"] for tx in batch}
            | {tx["destination_account_id"] for tx in batch}
        )
        tx_ids = [tx["transaction_id"] for tx in batch]
        as_of = max((tx["timestamp"] for tx in batch), default=self._start_time.strftime("%Y-%m-%dT%H:%M:%SZ"))
        graph_id = f"graph-{dataset_id}-{snapshot_id}"
        manifest = {
            "dataset_id": dataset_id,
            "graph": {
                "schema_version": "1.0.0",
                "graph_id": graph_id,
                "account_ids": account_ids,
                "transaction_ids": tx_ids,
                "as_of": as_of,
            },
            "snapshot": {
                "schema_version": "1.0.0",
                "graph_id": graph_id,
                "snapshot_id": snapshot_id,
                "as_of": as_of,
            },
        }
        from stratum_ml.features import build_account_features
        from stratum_ml.graphs.account_graph import build_account_graph
        from stratum_ml.graphs.snapshot import TransactionSnapshot, Transfer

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
            for tx in batch
        )
        tx_snapshot = TransactionSnapshot(
            dataset_id=dataset_id,
            snapshot_id=snapshot_id,
            as_of=as_of,
            transfers=transfers,
        )
        features = build_account_features(
            tx_snapshot,
            currency=self._currency,
            account_ids=account_ids,
        )
        account_graph = build_account_graph(tx_snapshot, features)

        from stratum_worker.pipeline.afce_input import load_daily_window_policy

        return LoadedSnapshot(
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            snapshot_id=snapshot_id,
            as_of=as_of,
            currency=self._currency,
            payload={
                "batch": batch,
                "manifest": manifest,
                "account_graph": account_graph,
                "config": dict(load_daily_window_policy()),
            },
        )
