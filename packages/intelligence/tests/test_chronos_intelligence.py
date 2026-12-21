import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.chronos.evolution import compute_evolution
from stratum_intelligence.chronos.intelligence import enrich_evolution
from stratum_intelligence.chronos.snapshots import prepare_snapshots
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


FIXTURE = Path(__file__).with_name("fixtures") / "spectra-inputs.json"
LINK = HoldingLink("run-01", "al-01", "al-02", 75)


def _keep_run(payload, run_id):
    for key in ("requests", "results", "allocations"):
        payload[key] = [row for row in payload[key] if row["run_id"] == run_id]


def _series(*payloads, window_days=7):
    transactions = {
        tx["transaction_id"]: tx for payload in payloads for tx in payload["transactions"]
    }
    snapshots = prepare_snapshots(
        transactions.values(), [payload["snapshot"] for payload in payloads],
        window_days=window_days,
    )
    return compute_evolution(snapshots)


@pytest.fixture
def history():
    late = json.loads(FIXTURE.read_bytes())
    early = deepcopy(late)
    _keep_run(early, "run-01")
    early["snapshot"] |= {
        "snapshot_id": "snap-early", "graph_id": "graph-early", "as_of": "2026-01-01T10:00:00Z",
    }
    early["candidate_ring"]["snapshot_id"] = "snap-early"
    early["graph"] |= {
        "graph_id": "graph-early", "as_of": "2026-01-01T10:00:00Z", "transaction_ids": ["tx-01"],
    }
    early["requests"][0] |= {"snapshot_id": "snap-early", "run_id": "run-early"}
    early["results"][0] |= {
        "snapshot_id": "snap-early", "run_id": "run-early", "allocation_ids": ["al-01"],
        "evidence_ids": ["ev-early"],
    }
    early["allocations"] = [early["allocations"][-1] | {
        "run_id": "run-early", "amount_minor": 50,
    }]
    early["transactions"] = early["transactions"][:1]
    return early, late


def test_adjacent_snapshots_retain_original_scores_and_spectra_role_evidence(history):
    early, late = history
    _keep_run(late, "run-01")
    late["candidate_ring"]["score"] = 0.8
    old = run_spectra(early)
    new = run_spectra(late, holding_links=[LINK])
    observed = _series(early, late)
    result = enrich_evolution(observed, [new, old])

    assert result.observed is observed
    assert result.snapshots[0].aegis.spectra is old
    assert result.snapshots[1].aegis.spectra is new
    assert [point.candidate_score for point in result.snapshots] == [0.7, 0.8]
    assert result.snapshots[0].role_counts == {"unknown": 2}
    assert result.snapshots[1].role_counts == {"pass_through": 1, "unknown": 1}
    change, = result.changes
    assert change.candidate_score_change == pytest.approx(0.1)
    role, = change.role_changes
    assert role.account_id == "B"
    assert (role.previous.role, role.current.role) == ("unknown", "pass_through")
    assert role.previous.evidence[0].evidence_ids == ("ev-early",)
    assert role.current.evidence[0].transaction_ids == ("tx-01", "tx-02")


def test_explicit_run_comparison_keeps_alternative_runs_separate(history):
    early, late = history
    late["transactions"].append(late["transactions"][-1] | {
        "transaction_id": "tx-03", "source_account_id": "C", "destination_account_id": "A",
        "amount_minor": 25,
    })
    late["graph"]["transaction_ids"].append("tx-03")
    late["allocations"].append(late["allocations"][-1] | {
        "allocation_id": "al-03", "transaction_id": "tx-03", "amount_minor": 25,
    })
    late["results"][1]["allocation_ids"].append("al-03")
    result = enrich_evolution(
        _series(early, late), [run_spectra(early), run_spectra(late, holding_links=[LINK])]
    )
    change, = result.changes
    complete, partial = change.current.concentration
    assert (complete.run_id, complete.attributed_incoming_minor) == ("run-01", 100)
    assert (partial.run_id, partial.attributed_incoming_minor) == ("run-02", 60)
    assert partial.budget_exhausted

    selected = change.compare_runs("run-early", "run-01")
    _, account = selected.accounts
    assert account.previous.exposure.account_id == account.current.exposure.account_id == "B"
    assert account.exposure_change_minor == 25
    assert account.current.review_required
    assert account.current.behavior.participation.forwarding_links == (LINK,)
    assert account.rapid_forwarding_change_minor is None
    assert account.repeated_attributed_counterparty_change == 0
    concentration_change, = selected.concentration_changes
    assert concentration_change.largest_account_share_change == -0.25
    partial_comparison = change.compare_runs("run-early", "run-02")
    assert partial_comparison.accounts[-1].exposure_change_minor is None
    assert partial_comparison.accounts[-1].repeated_attributed_counterparty_change is None
    assert partial_comparison.concentration_changes[0].largest_account_share_change is None
    with pytest.raises(ValueError, match="unknown AFCE run"):
        change.compare_runs("run-01", "run-02")


def test_concentration_separates_currencies_and_preserves_zero_exposure():
    payload = json.loads(FIXTURE.read_bytes())
    payload["transactions"][-1]["currency"] = "USD"
    payload["allocations"][1]["currency"] = "USD"
    series = enrich_evolution(_series(payload), [run_spectra(payload)])
    assert [
        (row.run_id, row.currency, row.attributed_incoming_minor, row.largest_account_share)
        for row in series.snapshots[0].concentration
    ] == [
        ("run-01", "INR", 75, 1.0), ("run-01", "USD", 0, None),
        ("run-02", "INR", 60, 1.0), ("run-02", "USD", 0, None),
    ]


def test_run_comparison_pairs_accounts_only_in_matching_currencies(history):
    early, late = history
    late["transactions"].append(late["transactions"][0] | {
        "transaction_id": "tx-usd", "currency": "USD", "timestamp": late["snapshot"]["as_of"],
    })
    late["graph"]["transaction_ids"].append("tx-usd")
    late["allocations"].append(late["allocations"][-1] | {
        "allocation_id": "al-usd", "transaction_id": "tx-usd", "currency": "USD",
    })
    late["results"][1]["allocation_ids"].append("al-usd")
    result = enrich_evolution(_series(early, late), [run_spectra(early), run_spectra(late)])
    change, = result.changes
    runs = change.compare_runs("run-early", "run-01")
    assert [(row.current.exposure.account_id, row.current.exposure.currency)
            for row in runs.accounts] == [("A", "INR"), ("B", "INR")]
    assert runs.accounts[-1].exposure_change_minor == 25
    assert [(row.currency, row.attributed_incoming_minor) for row in runs.current_concentration] == [
        ("INR", 75), ("USD", 75),
    ]


def test_missing_information_and_ring_id_changes_leave_deltas_undefined(history):
    early, late = history
    observations = _series(early, late)
    local = run_spectra(early)
    result = enrich_evolution(observations, [local])
    change, = result.changes
    assert change.current.candidate_score is None
    assert change.current.role_counts is None
    assert change.candidate_score_change is None
    assert change.role_changes is None
    assert change.current.metrics.transaction_count == 2
    with pytest.raises(ValueError, match="same ring"):
        change.compare_runs("run-early", "run-01")
    late["candidate_ring"]["ring_id"] = "renamed-ring"
    for request in late["requests"]:
        request["ring_id"] = "renamed-ring"
    change, = enrich_evolution(observations, [local, run_spectra(late)]).changes
    assert change.current.aegis is not None
    assert change.candidate_score_change is None
    assert change.role_changes is None


def test_join_rejects_wrong_snapshot_cutoff_and_transaction_evidence(history):
    early, late = history
    result = run_spectra(late)
    with pytest.raises(ValueError, match="unknown Chronos snapshot"):
        enrich_evolution(_series(early), [result])
    with pytest.raises(ValueError, match="multiple Spectra results"):
        enrich_evolution(_series(late), [result, result])
    for field, value in [("graph_id", "other-graph"), ("as_of", "2026-01-01T10:06:00Z")]:
        different = deepcopy(late)
        different["snapshot"][field] = value
        with pytest.raises(ValueError, match="graph or cutoff differs"):
            enrich_evolution(_series(different), [result])
    changed = deepcopy(late)
    changed["transactions"][0]["amount_minor"] += 1
    with pytest.raises(ValueError, match="transactions differ"):
        enrich_evolution(_series(changed), [result])


def test_spectra_retains_earlier_history_without_changing_rolling_window():
    payload = json.loads(FIXTURE.read_bytes())
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": "historical", "timestamp": "2025-12-20T10:00:00Z",
    })
    payload["graph"]["transaction_ids"].append("historical")
    spectra = run_spectra(payload)
    point, = enrich_evolution(_series(payload), [spectra]).snapshots
    assert point.metrics.transaction_count == 2
    assessment = next(row for row in point.aegis.assessments if row.exposure.account_id == "B")
    assert assessment.behavior.historical_receipt_ids == ("historical",)
    assert assessment.exposure.observed_incoming_minor == 200
