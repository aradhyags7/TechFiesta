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


def test_amlsim_loader_missing_inputs_raises(tmp_path: pathlib.Path) -> None:
    _write_extract(tmp_path)
    loader = AMLSimDatasetLoader(benchmarks_root=tmp_path, inputs_version="missing-inputs")
    with pytest.raises(MissingDatasetError, match="frozen input file not found"):
        loader.load(
            dataset_id="amlsim-24k",
            dataset_version="amlsim-24k-v1",
            snapshot_id="S1",
            as_of="2017-01-14T23:59:59Z",
        )


def test_real_24k_loader_loads_account_graph_and_scores_if_available() -> None:
    import os

    pytest.importorskip("torch")
    pytest.importorskip("torch_geometric")
    pytest.importorskip("igraph")
    pytest.importorskip("stratum_ml")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        pytest.skip("LOCALAPPDATA not set")
    root = pathlib.Path(local_app_data) / "STRATUM" / "benchmarks"
    ckpt = pathlib.Path(os.environ.get("STRATUM_TEST_CHECKPOINT") or (
        pathlib.Path(local_app_data) / "STRATUM" / "models" / "amlsim-24k-graphsage-std-v1.pt"
    ))
    if not (root / "amlsim-24k-inputs-v1" / "amlsim-24k-2017-02-11" / "features.jsonl").is_file() or not ckpt.is_file():
        pytest.skip("Local AMLSim 24K inputs or checkpoint not available")

    from stratum_worker.pipeline import GraphSAGEMLAdapter

    loader = AMLSimDatasetLoader(
        benchmarks_root=root,
        currency="USD",
        inputs_version="amlsim-24k-inputs-v1",
    )
    snap = loader.load(
        dataset_id="amlsim-24k",
        dataset_version="amlsim-24k-v1",
        snapshot_id="amlsim-24k-2017-02-11",
        as_of="2017-02-11T23:59:59Z",
    )
    graph = snap.payload["account_graph"]
    assert len(graph.account_rows) == 24086
    assert len(graph.forward_edge_index[0]) == 552992
    assert "truth" not in snap.payload

    adapter = GraphSAGEMLAdapter.from_checkpoint(ckpt)
    handoff = adapter.infer(snap, run_id="smoke-feb11")
    assert len(handoff.risk_scores) == 24086
    assert handoff.inference_result["snapshot_id"] == "amlsim-24k-2017-02-11"


def test_real_24k_prefreeze_snapshot_is_rejected() -> None:
    import os

    pytest.importorskip("torch")
    pytest.importorskip("torch_geometric")
    pytest.importorskip("stratum_ml")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        pytest.skip("LOCALAPPDATA not set")
    root = pathlib.Path(local_app_data) / "STRATUM" / "benchmarks"
    ckpt = pathlib.Path(os.environ.get("STRATUM_TEST_CHECKPOINT") or (
        pathlib.Path(local_app_data) / "STRATUM" / "models" / "amlsim-24k-graphsage-std-v1.pt"
    ))
    if not (root / "amlsim-24k-inputs-v1" / "amlsim-24k-2017-01-14" / "features.jsonl").is_file() or not ckpt.is_file():
        pytest.skip("Local AMLSim 24K inputs or checkpoint not available")

    from stratum_worker.pipeline import GraphSAGEMLAdapter, MLInferenceError

    loader = AMLSimDatasetLoader(
        benchmarks_root=root,
        currency="USD",
        inputs_version="amlsim-24k-inputs-v1",
    )
    snap = loader.load(
        dataset_id="amlsim-24k",
        dataset_version="amlsim-24k-v1",
        snapshot_id="amlsim-24k-2017-01-14",
        as_of="2017-01-14T23:59:59Z",
    )
    adapter = GraphSAGEMLAdapter.from_checkpoint(ckpt)
    with pytest.raises(MLInferenceError, match="precedes the training freeze"):
        adapter.infer(snap, run_id="smoke-jan14-rejected")
