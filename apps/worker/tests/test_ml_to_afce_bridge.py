"""Tests for WorkerHandoff -> AFCE request/config bridge (no fabricated candidates)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from stratum_worker.pipeline import (
    MLInferenceError,
    candidate_to_afce_inputs,
)


def test_candidate_to_afce_inputs_maps_first_seeded_candidate() -> None:
    empty_cand = SimpleNamespace(
        ring=SimpleNamespace(snapshot_id="S1", ring_id="R0", account_ids=("A0",), score=0.1),
        hints=SimpleNamespace(seed_transaction_ids=()),
    )
    seeded_cand = SimpleNamespace(
        ring=SimpleNamespace(snapshot_id="S1", ring_id="R1", account_ids=("A1", "A2"), score=0.82),
        hints=SimpleNamespace(seed_transaction_ids=("TX-01",)),
    )
    handoff = SimpleNamespace(candidates=(empty_cand, seeded_cand))

    req, cfg = candidate_to_afce_inputs(
        handoff, run_id="RUN-1", observed_at="2017-01-15T00:00:00Z"
    )
    assert req == {
        "schema_version": "1.0.0",
        "run_id": "RUN-1",
        "snapshot_id": "S1",
        "ring_id": "R1",
        "seed_transaction_ids": ["TX-01"],
        "max_states": 1000,
    }
    assert cfg["candidate"] == {
        "schema_version": "1.0.0",
        "snapshot_id": "S1",
        "ring_id": "R1",
        "account_ids": ["A1", "A2"],
        "score": 0.82,
    }
    assert cfg["observed_at"] == "2017-01-15T00:00:00Z"


def test_candidate_to_afce_inputs_rejects_seedless_handoff() -> None:
    handoff = SimpleNamespace(candidates=())
    with pytest.raises(MLInferenceError, match="no candidate ring with seed_transaction_ids"):
        candidate_to_afce_inputs(handoff, run_id="RUN-1", observed_at="2017-01-15T00:00:00Z")

def test_supported_candidate_precedes_higher_ranked_fallback() -> None:
    def candidate(key, supported):
        return SimpleNamespace(
            ring=SimpleNamespace(snapshot_id="S1", ring_id=key, account_ids=("A", "B"), score=0.5),
            hints=SimpleNamespace(seed_transaction_ids=(key + "-tx",), has_supported_seed=supported),
        )

    handoff = SimpleNamespace(candidates=(candidate("fallback", False), candidate("trace", True)))
    request, _ = candidate_to_afce_inputs(handoff, run_id="run", observed_at="2017-02-11T00:00:00Z")
    assert request["ring_id"] == "trace"
    assert request["seed_transaction_ids"] == ["trace-tx"]
