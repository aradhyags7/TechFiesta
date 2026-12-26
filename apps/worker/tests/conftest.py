"""Pytest configuration for stratum_worker tests."""

from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


@pytest.fixture
def seeded_loader():
    from stratum_worker.pipeline import DatasetLoader, LoadedSnapshot

    cutoff = "2026-01-14T23:59:59Z"
    batch = [
        dict(schema_version="1.0.0", dataset_id="ds-1", transaction_id=tx,
             source_account_id=src, destination_account_id=dst,
             amount_minor=amount, currency="USD", timestamp=timestamp, channel="sim")
        for tx, src, dst, amount, timestamp in (
            ("tx-1", "acct-0", "acct-1", 1200, "2026-01-14T23:58:00Z"),
            ("tx-2", "acct-1", "acct-2", 500, cutoff),
        )
    ]
    manifest = {
        "dataset_id": "ds-1",
        "snapshot": {"schema_version": "1.0.0", "snapshot_id": "snap-1",
                     "graph_id": "graph-1", "as_of": cutoff},
        "graph": {"schema_version": "1.0.0", "graph_id": "graph-1", "as_of": cutoff,
                  "account_ids": ["acct-0", "acct-1", "acct-2"], "transaction_ids": ["tx-1", "tx-2"]},
    }
    loader = Mock(spec=DatasetLoader)
    loader.load.return_value = LoadedSnapshot(
        "ds-1", "v1", "snap-1", cutoff, "USD", {"batch": batch, "manifest": manifest}
    )
    return loader


@pytest.fixture
def seeded_ml():
    from stratum_worker.pipeline import MLInferenceAdapter

    candidate = SimpleNamespace(
        ring=SimpleNamespace(snapshot_id="snap-1", ring_id="ring-1",
                             account_ids=("acct-1", "acct-2"), score=0.8),
        hints=SimpleNamespace(seed_transaction_ids=("tx-1",), has_supported_seed=True),
    )
    adapter = Mock(spec=MLInferenceAdapter)
    adapter.infer.return_value = SimpleNamespace(candidates=(candidate,))
    return adapter
