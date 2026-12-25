"""Fixture-based tests for SubprocessAFCEAdapter's stratum-cli JSON contract."""

from __future__ import annotations

import json
import pathlib
import subprocess
from unittest.mock import patch

import pytest

from stratum_worker.pipeline import AFCEExecutionError, LoadedSnapshot, SubprocessAFCEAdapter

_JOB_JSON = (
    pathlib.Path(__file__).resolve().parents[3]
    / "crates"
    / "stratum-cli"
    / "tests"
    / "job.json"
)


def _load_job() -> dict[str, object]:
    return json.loads(_JOB_JSON.read_text(encoding="utf-8"))


def test_build_envelope_matches_stratum_cli_fixture() -> None:
    job = _load_job()
    snap = LoadedSnapshot(
        dataset_id="synthetic-01",
        dataset_version="v1",
        snapshot_id="S1",
        as_of="2026-01-01T10:05:00Z",
        currency="INR",
        payload={
            "batch": job["batch"],
            "manifest": job["manifest"],
            "config": job["config"],
        },
    )
    envelope = SubprocessAFCEAdapter.build_envelope(job["request"], snapshot=snap)  # type: ignore[arg-type]
    assert envelope == job


def test_build_envelope_rejects_missing_keys() -> None:
    snap = LoadedSnapshot("ds-1", "v1", "S1", "2026-01-01T10:05:00Z", "INR", payload={"batch": []})
    with pytest.raises(AFCEExecutionError, match="missing required stratum-cli envelope keys"):
        SubprocessAFCEAdapter.build_envelope({"run_id": "R1"}, snapshot=snap)


def test_parse_output_and_invalid_responses() -> None:
    snap = LoadedSnapshot("synthetic-01", "v1", "S1", "2026-01-01T10:05:00Z", "INR")
    req = {"run_id": "R1"}
    cli_stdout = {
        "v1": {
            "result": {"run_id": "R1", "budget_exhausted": False},
            "metrics": {"explored": 42, "pruned": 7, "elapsed_ms": 3},
            "evidence": [{"evidence_id": "EV-1", "transaction_ids": ["TX-01"]}],
        },
        "manifest": {
            "lineage_ring_ids": {"S1": "C1"},
            "identifier_associations": [{"evidence_id": "ASSOC-1"}],
        },
    }
    out = SubprocessAFCEAdapter.parse_output(cli_stdout, request=req, snapshot=snap)
    assert out.run_id == "R1"
    assert out.metrics["explored"] == 42
    assert out.lineage_ring_ids == {"S1": "C1"}
    assert len(out.afce_evidence) == 1
    assert len(out.identifier_associations) == 1

    with pytest.raises(AFCEExecutionError, match="'v1'"):
        SubprocessAFCEAdapter.parse_output({"result": {}}, request=req, snapshot=snap)
    with pytest.raises(AFCEExecutionError, match="'result' and 'metrics'"):
        SubprocessAFCEAdapter.parse_output({"v1": {}}, request=req, snapshot=snap)


def test_run_handles_nonzero_exit_and_malformed_json(tmp_path: pathlib.Path) -> None:
    cli = tmp_path / "stratum-cli.exe"
    cli.write_bytes(b"")
    job = _load_job()
    snap = LoadedSnapshot(
        "synthetic-01",
        "v1",
        "S1",
        "2026-01-01T10:05:00Z",
        "INR",
        payload={"batch": job["batch"], "manifest": job["manifest"], "config": job["config"]},
    )
    adapter = SubprocessAFCEAdapter(cli)

    with patch("subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(
            args=[str(cli), "afce"], returncode=1, stdout="", stderr='{"error":"invalid_job"}'
        )
        with pytest.raises(AFCEExecutionError, match="exited with code 1"):
            adapter.run(job["request"], snapshot=snap)  # type: ignore[arg-type]

        mock_run.return_value = subprocess.CompletedProcess(
            args=[str(cli), "afce"], returncode=0, stdout="{bad json", stderr=""
        )
        with pytest.raises(AFCEExecutionError, match="malformed JSON"):
            adapter.run(job["request"], snapshot=snap)  # type: ignore[arg-type]


def test_parse_output_preserves_native_manifest_hash_and_ordered_paths() -> None:
    snap = LoadedSnapshot(
        dataset_id="ds1",
        dataset_version="v1",
        snapshot_id="s1",
        as_of="2017-02-11T00:00:00Z",
        currency="USD",
        payload={},
    )
    payload = {
        "v1": {"result": {"evidence_ids": []}, "metrics": {"explored": 2, "pruned": 0, "elapsed_ms": 1}},
        "manifest": {
            "lineage_ring_ids": {"s1": "ring-1"},
            "leads": [{"currency": "USD", "outcome": "witness", "paths": [["tx-2", "tx-1"], ["tx-3"]]}],
        },
        "manifest_sha256": "abc123def456",
    }
    out = SubprocessAFCEAdapter.parse_output(payload, request={"run_id": "r1"}, snapshot=snap)
    assert out.manifest_sha256 == "abc123def456"
    assert out.native_manifest is not None
    assert out.native_manifest["leads"][0]["outcome"] == "witness"
    assert out.native_manifest["leads"][0]["paths"] == [["tx-2", "tx-1"], ["tx-3"]]

    with pytest.raises(AFCEExecutionError, match="manifest"):
        SubprocessAFCEAdapter.parse_output({**payload, "manifest": "bad"}, request={"run_id": "r1"}, snapshot=snap)
    with pytest.raises(AFCEExecutionError, match="manifest_sha256"):
        SubprocessAFCEAdapter.parse_output({**payload, "manifest_sha256": ""}, request={"run_id": "r1"}, snapshot=snap)
