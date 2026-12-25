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
        scenario_id: str = "fan-in",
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
        self._start_time = start_time or dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
        self._currency = currency

    def load(
        self, *, dataset_id: str, dataset_version: str, snapshot_id: str
    ) -> LoadedSnapshot:
        from stratum_simulation.scenarios import generate_scenario

        # Intentionally discard GroundTruth (_truth) for strict truth-label isolation.
        txs, _truth = generate_scenario(
            self._scenario_id,
            dataset_id=dataset_id,
            seed=self._seed,
            account_count=self._account_count,
            event_count=self._event_count,
            start_time=self._start_time,
            currency=self._currency,
        )
        batch = [_to_tx_dict(tx, dataset_id=dataset_id) for tx in txs]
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
        return LoadedSnapshot(
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            snapshot_id=snapshot_id,
            as_of=as_of,
            currency=self._currency,
            payload={"batch": batch, "manifest": manifest},
        )
