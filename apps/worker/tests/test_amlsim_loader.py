"""Unit tests for AMLSimDatasetLoader point-in-time filtering and truth isolation."""

from __future__ import annotations

import json
import pathlib

import pytest

from stratum_worker.pipeline import MissingDatasetError
from stratum_worker.pipeline.afce_input import prepare_afce_envelope_payload
from stratum_worker.pipeline.amlsim_loader import AMLSimDatasetLoader


def _write_extract(root: pathlib.Path, version: str = "amlsim-24k-v1") -> pathlib.Path:
    d = root / version
    (d / "truth").mkdir(parents=True)
    (d / "manifest.json").write_text(
        json.dumps({"dataset_id": "amlsim-24k", "observation_end": "2017-01-14T23:59:59Z"}),
        encoding="utf-8",
    )
    (d / "accounts.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"schema_version": "1.0.0", "account_id": "A1"}),
                json.dumps({"schema_version": "1.0.0", "account_id": "A2"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (d / "transactions.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "schema_version": "1.0.0",
                        "transaction_id": "TX-1",
                        "dataset_id": "amlsim-24k",
                        "source_account_id": "A1",
                        "destination_account_id": "A2",
                        "amount_minor": 1000,
                        "currency": "USD",
                        "timestamp": "2017-01-10T00:00:00Z",
                    }
                ),
                json.dumps(
                    {
                        "schema_version": "1.0.0",
                        "transaction_id": "TX-FUTURE",
                        "dataset_id": "amlsim-24k",
                        "source_account_id": "A2",
                        "destination_account_id": "A1",
                        "amount_minor": 500,
                        "currency": "USD",
                        "timestamp": "2017-02-01T00:00:00Z",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    # Ground-truth file that must NEVER be loaded into snapshot.payload.
    (d / "truth" / "alert-transactions.jsonl").write_text(
        json.dumps({"transaction_id": "TX-1", "is_sar": True}) + "\n",
        encoding="utf-8",
    )
    return d


def test_amlsim_loader_filters_future_txs_and_isolates_truth(tmp_path: pathlib.Path) -> None:
    _write_extract(tmp_path)
    loader = AMLSimDatasetLoader(benchmarks_root=tmp_path, currency="USD")
    snap = loader.load(
        dataset_id="amlsim-24k",
        dataset_version="amlsim-24k-v1",
        snapshot_id="S1",
        as_of="2017-01-14T23:59:59Z",
    )
    assert [tx["transaction_id"] for tx in snap.payload["batch"]] == ["TX-1"]
    assert snap.payload["manifest"]["graph"]["transaction_ids"] == ["TX-1"]
    assert "truth" not in snap.payload

    # Compatible with prepare_afce_envelope_payload when afce_config is supplied
    cfg = {
        "candidate": {"schema_version": "1.0.0", "snapshot_id": "S1", "ring_id": "R1", "account_ids": ["A1", "A2"], "score": 0.9},
        "observed_at": "2017-01-15T00:00:00Z",
        "depth": 3,
        "gap_seconds": 600,
        "horizon_seconds": 1200,
        "max_paths": 50,
        "overlap_bps": 5000,
    }
    prepared = prepare_afce_envelope_payload(snapshot=snap, job_configuration={"afce_config": cfg})
    assert prepared["batch"] == snap.payload["batch"]
    assert prepared["manifest"] == snap.payload["manifest"]
    assert prepared["config"] == cfg


def test_amlsim_loader_missing_extract_raises(tmp_path: pathlib.Path) -> None:
    loader = AMLSimDatasetLoader(benchmarks_root=tmp_path)
    with pytest.raises(MissingDatasetError):
        loader.load(dataset_id="amlsim-24k", dataset_version="missing", snapshot_id="S1")
