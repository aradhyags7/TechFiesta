"""Concrete DatasetLoader reading normalized IBM AMLSim extracts outside Git.

Reuses the existing extract layout produced by ``packages/ml/tools/amlsim_extract.py``
(default root: ``%LOCALAPPDATA%/STRATUM/benchmarks``):
- ``manifest.json``
- ``accounts.jsonl`` (``domain/account`` v1)
- ``transactions.jsonl`` (``domain/transaction`` v1)

Ground-truth files under ``truth/`` are intentionally NEVER loaded here.
"""

from __future__ import annotations

import json
import os
import pathlib
from typing import Any

from .adapters import DatasetLoader, LoadedSnapshot
from .errors import MissingDatasetError


def default_benchmarks_root() -> pathlib.Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return pathlib.Path(local_app_data) / "STRATUM" / "benchmarks"
    return pathlib.Path.home() / ".stratum" / "benchmarks"


def _read_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
    return rows


class AMLSimDatasetLoader(DatasetLoader):
    """Loads point-in-time STRATUM snapshots from a normalized AMLSim extract directory."""

    def __init__(
        self,
        benchmarks_root: str | pathlib.Path | None = None,
        *,
        currency: str = "USD",
    ) -> None:
        self._root = (
            pathlib.Path(benchmarks_root)
            if benchmarks_root is not None
            else default_benchmarks_root()
        )
        self._currency = currency

    def load(
        self,
        *,
        dataset_id: str,
        dataset_version: str,
        snapshot_id: str,
        as_of: str | None = None,
    ) -> LoadedSnapshot:
        extract_dir = self._root / dataset_version
        manifest_path = extract_dir / "manifest.json"
        accounts_path = extract_dir / "accounts.jsonl"
        tx_path = extract_dir / "transactions.jsonl"

        for required in (manifest_path, accounts_path, tx_path):
            if not required.is_file():
                raise MissingDatasetError(
                    f"AMLSim extract file not found: '{required}'"
                )

        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        cutoff = as_of or manifest_data.get("observation_end") or manifest_data.get("as_of")
        if not isinstance(cutoff, str) or not cutoff:
            raise MissingDatasetError(
                f"Cannot determine snapshot cutoff timestamp from '{manifest_path}'"
            )

        # Intentionally never read extract_dir / "truth" (ground-truth isolation).
        accounts = _read_jsonl(accounts_path)
        all_txs = _read_jsonl(tx_path)

        # Point-in-time filter: exclude any transaction strictly after cutoff.
        visible_txs = [
            tx for tx in all_txs if isinstance(tx.get("timestamp"), str) and tx["timestamp"] <= cutoff
        ]
        account_ids = sorted(
            {a["account_id"] for a in accounts if isinstance(a.get("account_id"), str)}
        )
        tx_ids = [tx["transaction_id"] for tx in visible_txs if isinstance(tx.get("transaction_id"), str)]
        graph_id = f"graph-{dataset_id}-{snapshot_id}"

        afce_manifest = {
            "dataset_id": dataset_id,
            "graph": {
                "schema_version": "1.0.0",
                "graph_id": graph_id,
                "account_ids": account_ids,
                "transaction_ids": tx_ids,
                "as_of": cutoff,
            },
            "snapshot": {
                "schema_version": "1.0.0",
                "graph_id": graph_id,
                "snapshot_id": snapshot_id,
                "as_of": cutoff,
            },
        }

        return LoadedSnapshot(
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            snapshot_id=snapshot_id,
            as_of=cutoff,
            currency=self._currency,
            payload={
                "batch": visible_txs,
                "manifest": afce_manifest,
            },
        )
