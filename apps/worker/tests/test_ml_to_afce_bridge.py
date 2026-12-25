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


def test_candidates_to_afce_inputs_assigns_distinct_retry_stable_run_ids():
    from types import SimpleNamespace
    import pytest
    from stratum_worker.pipeline.errors import MLInferenceError
    from stratum_worker.pipeline.ml_adapter import (
        candidates_to_afce_inputs,
        derive_candidate_afce_run_id,
    )

    handoff = SimpleNamespace(
        candidates=(
            SimpleNamespace(
                ring=SimpleNamespace(snapshot_id="s1", ring_id="ring-a", account_ids=("1", "2"), score=0.9),
                hints=SimpleNamespace(seed_transaction_ids=("tx-1",), has_supported_seed=True),
            ),
            SimpleNamespace(
                ring=SimpleNamespace(snapshot_id="s1", ring_id="ring-b", account_ids=("3", "4"), score=0.8),
                hints=SimpleNamespace(seed_transaction_ids=("tx-2",), has_supported_seed=True),
            ),
        )
    )
    first = candidates_to_afce_inputs(handoff, run_id="run-parent", observed_at="2017-02-11T00:00:00Z", max_candidates=5)
    retry = candidates_to_afce_inputs(handoff, run_id="run-parent", observed_at="2017-02-11T00:00:00Z", max_candidates=5)
    assert len(first) == 2
    assert first[0][0]["run_id"] != first[1][0]["run_id"]
    assert first[0][0]["run_id"] == retry[0][0]["run_id"]
    assert first[1][0]["run_id"] == retry[1][0]["run_id"]
    assert first[0][0]["run_id"] == derive_candidate_afce_run_id("run-parent", "ring-a")

    with pytest.raises(MLInferenceError):
        derive_candidate_afce_run_id("", "ring-a")
    with pytest.raises(MLInferenceError):
        derive_candidate_afce_run_id("run-parent", "   ")
