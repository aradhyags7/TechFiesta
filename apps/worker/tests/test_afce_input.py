"""Tests for strict AFCE input preparation without fabricated business data."""

from __future__ import annotations

import json
import pathlib

import pytest

from stratum_worker.pipeline import InvalidJobConfigError, LoadedSnapshot
from stratum_worker.pipeline.afce_input import prepare_afce_envelope_payload

_JOB_JSON = (
    pathlib.Path(__file__).resolve().parents[3]
    / "crates"
    / "stratum-cli"
    / "tests"
    / "job.json"
)


def _load_job() -> dict[str, object]:
    return json.loads(_JOB_JSON.read_text(encoding="utf-8"))


def test_prepare_afce_envelope_payload_from_snapshot_and_job_config() -> None:
    job = _load_job()
    snap = LoadedSnapshot(
        dataset_id="synthetic-01",
        dataset_version="v1",
        snapshot_id="S1",
        as_of="2026-01-01T10:05:00Z",
        currency="INR",
        payload={"batch": job["batch"], "manifest": job["manifest"]},
    )
    prepared = prepare_afce_envelope_payload(
        snapshot=snap,
        job_configuration={"afce_config": job["config"]},
    )
    assert prepared["batch"] == job["batch"]
    assert prepared["manifest"] == job["manifest"]
    assert prepared["config"] == job["config"]


def test_prepare_rejects_mismatched_dataset_and_missing_config() -> None:
    job = _load_job()
    bad_snap = LoadedSnapshot(
        dataset_id="WRONG-DS",
        dataset_version="v1",
        snapshot_id="S1",
        as_of="2026-01-01T10:05:00Z",
        currency="INR",
        payload={"batch": job["batch"], "manifest": job["manifest"], "config": job["config"]},
    )
    with pytest.raises(InvalidJobConfigError, match="dataset_id"):
        prepare_afce_envelope_payload(snapshot=bad_snap)

    no_cfg_snap = LoadedSnapshot(
        dataset_id="synthetic-01",
        dataset_version="v1",
        snapshot_id="S1",
        as_of="2026-01-01T10:05:00Z",
        currency="INR",
        payload={"batch": job["batch"], "manifest": job["manifest"]},
    )
    with pytest.raises(InvalidJobConfigError, match="AFCE config is missing"):
        prepare_afce_envelope_payload(snapshot=no_cfg_snap)
