"""Tests for GraphSAGEMLAdapter checkpoint loading and invalid input handling."""

from __future__ import annotations

import os
import pathlib

import pytest

from stratum_worker.pipeline import (
    GraphSAGEMLAdapter,
    LoadedSnapshot,
    MLInferenceError,
    load_graphsage_checkpoint,
)


def test_missing_checkpoint_raises_ml_inference_error(tmp_path: pathlib.Path) -> None:
    with pytest.raises(MLInferenceError, match="checkpoint not found"):
        load_graphsage_checkpoint(tmp_path / "missing.pt")


def test_invalid_snapshot_payload_raises_ml_inference_error() -> None:
    pytest.importorskip("torch")
    pytest.importorskip("torch_geometric")
    pytest.importorskip("stratum_ml")

    adapter = GraphSAGEMLAdapter(model=object())
    snap = LoadedSnapshot(
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id="snap-1",
        as_of="2017-01-14T23:59:59Z",
        currency="USD",
        payload={"not_an_account_graph": True},
    )
    with pytest.raises(MLInferenceError, match="AccountGraph"):
        adapter.infer(snap, run_id="run-1")


def test_loads_real_amlsim_checkpoint_if_present() -> None:
    pytest.importorskip("torch")
    pytest.importorskip("torch_geometric")
    pytest.importorskip("stratum_ml")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        pytest.skip("LOCALAPPDATA not set")
    ckpt = pathlib.Path(os.environ.get("STRATUM_TEST_CHECKPOINT") or (
        pathlib.Path(local_app_data) / "STRATUM" / "models" / "amlsim-24k-graphsage-std-v1.pt"
    ))
    if not ckpt.is_file():
        pytest.skip("Trained AMLSim checkpoint not present locally")

    model = load_graphsage_checkpoint(ckpt)
    assert model.model_version == os.environ.get("STRATUM_TEST_MODEL_VERSION", "amlsim-24k-graphsage-std-v1")
    assert model.input_standardizer is not None
