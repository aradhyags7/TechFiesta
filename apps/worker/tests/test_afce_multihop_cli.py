"""Real compiled stratum-cli.exe tests for multi-hop AFCE evidence discovery."""

from __future__ import annotations

import pathlib

import pytest

from stratum_worker.pipeline import LoadedSnapshot, SubprocessAFCEAdapter

_CLI = pathlib.Path(__file__).resolve().parents[3] / "crates" / "target" / "release" / "stratum-cli.exe"


def _run_cli(
    *,
    txs: list[dict[str, object]],
    accounts: list[str],
    seed_tx: str,
    ring_accounts: list[str],
    as_of: str = "2026-01-01T12:00:00Z",
    observed_at: str = "2026-01-01T12:05:00Z",
    gap_seconds: int = 600,
    horizon_seconds: int = 1800,
):
    if not _CLI.is_file():
        pytest.skip("Compiled stratum-cli.exe not available")
    snap = LoadedSnapshot(
        dataset_id="synthetic-mh",
        dataset_version="v1",
        snapshot_id="S1",
        as_of=as_of,
        currency="INR",
        payload={
            "batch": txs,
            "manifest": {
                "dataset_id": "synthetic-mh",
                "graph": {
                    "schema_version": "1.0.0",
                    "graph_id": "G1",
                    "account_ids": accounts,
                    "transaction_ids": [t["transaction_id"] for t in txs],
                    "as_of": as_of,
                },
                "snapshot": {
                    "schema_version": "1.0.0",
                    "graph_id": "G1",
                    "snapshot_id": "S1",
                    "as_of": as_of,
                },
            },
            "config": {
                "candidate": {
                    "schema_version": "1.0.0",
                    "snapshot_id": "S1",
                    "ring_id": "C1",
                    "account_ids": ring_accounts,
                    "score": 0.9,
                },
                "observed_at": observed_at,
                "depth": 4,
                "gap_seconds": gap_seconds,
                "horizon_seconds": horizon_seconds,
                "max_paths": 50,
                "overlap_bps": 5000,
            },
        },
    )
    req = {
        "schema_version": "1.0.0",
        "run_id": "R1",
        "snapshot_id": "S1",
        "ring_id": "C1",
        "seed_transaction_ids": [seed_tx],
        "max_states": 100,
    }
    return SubprocessAFCEAdapter(_CLI).run(req, snapshot=snap)


def _tx(tx_id: str, src: str, dst: str, amount: int, ts: str) -> dict[str, object]:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": "synthetic-mh",
        "source_account_id": src,
        "destination_account_id": dst,
        "amount_minor": amount,
        "currency": "INR",
        "timestamp": ts,
    }


def test_valid_multihop_chain_emits_evidence() -> None:
    out = _run_cli(
        txs=[
            _tx("TX-01", "A", "B", 10000, "2026-01-01T10:00:00Z"),
            _tx("TX-02", "B", "C", 9000, "2026-01-01T10:05:00Z"),
            _tx("TX-03", "C", "D", 8000, "2026-01-01T10:10:00Z"),
        ],
        accounts=["A", "B", "C", "D"],
        seed_tx="TX-01",
        ring_accounts=["A", "B"],
    )
    assert len(out.afce_evidence) >= 1
    ev_txs = set(out.afce_evidence[0]["transaction_ids"])
    assert {"TX-01", "TX-02"}.issubset(ev_txs)
    assert out.metrics["explored"] >= 1


def test_invalid_temporal_gap_produces_no_multihop_evidence() -> None:
    out = _run_cli(
        txs=[
            _tx("TX-01", "A", "B", 10000, "2026-01-01T10:00:00Z"),
            _tx("TX-02", "B", "C", 9000, "2026-01-01T12:00:00Z"),
        ],
        accounts=["A", "B", "C"],
        seed_tx="TX-01",
        ring_accounts=["A", "B"],
        gap_seconds=600,
    )
    assert out.result["budget_exhausted"] is False
    assert len(out.afce_evidence) == 0


def test_disconnected_transfers_and_single_tx_produce_no_evidence() -> None:
    disc = _run_cli(
        txs=[
            _tx("TX-01", "A", "B", 10000, "2026-01-01T10:00:00Z"),
            _tx("TX-02", "C", "D", 9000, "2026-01-01T10:05:00Z"),
        ],
        accounts=["A", "B", "C", "D"],
        seed_tx="TX-01",
        ring_accounts=["A", "B"],
    )
    assert len(disc.afce_evidence) == 0

    single = _run_cli(
        txs=[_tx("TX-01", "A", "B", 10000, "2026-01-01T10:00:00Z")],
        accounts=["A", "B"],
        seed_tx="TX-01",
        ring_accounts=["A", "B"],
    )
    assert len(single.afce_evidence) == 0


def test_cyclic_graph_preserves_valid_path_without_duplicate_evidence() -> None:
    out = _run_cli(
        txs=[
            _tx("TX-01", "A", "B", 10000, "2026-01-01T10:00:00Z"),
            _tx("TX-02", "B", "C", 9000, "2026-01-01T10:05:00Z"),
            # Unrelated cycle X -> Y -> X
            _tx("TX-CYC-1", "X", "Y", 5000, "2026-01-01T10:02:00Z"),
            _tx("TX-CYC-2", "Y", "X", 5000, "2026-01-01T10:04:00Z"),
        ],
        accounts=["A", "B", "C", "X", "Y"],
        seed_tx="TX-01",
        ring_accounts=["A", "B"],
    )
    assert len(out.afce_evidence) == 1
    ev_txs = set(out.afce_evidence[0]["transaction_ids"])
    assert {"TX-01", "TX-02"}.issubset(ev_txs)
    assert "TX-CYC-1" not in ev_txs and "TX-CYC-2" not in ev_txs


def test_duplicate_transaction_id_is_rejected() -> None:
    from stratum_worker.pipeline import AFCEExecutionError

    with pytest.raises(AFCEExecutionError, match="exited with code"):
        _run_cli(
            txs=[
                _tx("TX-DUP", "A", "B", 10000, "2026-01-01T10:00:00Z"),
                _tx("TX-DUP", "B", "C", 9000, "2026-01-01T10:05:00Z"),
            ],
            accounts=["A", "B", "C"],
            seed_tx="TX-DUP",
            ring_accounts=["A", "B"],
        )
