import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.spectra.inputs import load_spectra_inputs
from stratum_intelligence.spectra.role_rules import propose_roles
from stratum_intelligence.spectra.temporal import HoldingLink


def _case(edges, amounts=None):
    """Build a controlled snapshot around account B with one completed run."""
    fixture = Path(__file__).with_name("fixtures") / "spectra-inputs.json"
    payload = json.loads(fixture.read_bytes())
    payload["candidate_ring"]["account_ids"] = ["B"]
    payload["graph"]["account_ids"] = sorted({account for edge in edges for account in edge})
    payload["graph"]["transaction_ids"] = []
    payload["requests"] = [payload["requests"][0]]
    payload["results"] = [payload["results"][1]]
    payload["results"][0]["allocation_ids"] = []
    transfer = payload["transactions"][0]
    allocation = payload["allocations"][-1]
    payload["transactions"] = []
    payload["allocations"] = []
    if amounts is None:
        amounts = [100] * len(edges)
    for index, (edge, amount) in enumerate(zip(edges, amounts, strict=True)):
        source, destination = edge
        tx_id = f"tx-{index + 1:02}"
        allocation_id = f"al-{index + 1:02}"
        payload["graph"]["transaction_ids"].append(tx_id)
        payload["transactions"].append(transfer | {
            "transaction_id": tx_id,
            "source_account_id": source,
            "destination_account_id": destination,
            "timestamp": f"2026-01-01T10:00:{index:02}Z",
        })
        if amount:
            payload["results"][0]["allocation_ids"].append(allocation_id)
            payload["allocations"].append(allocation | {
                "transaction_id": tx_id,
                "allocation_id": allocation_id,
                "amount_minor": amount,
            })
    return payload


@pytest.mark.parametrize(
    ("edges", "role"),
    [
        (["AB", "CB", "DB"], "collector"),
        (["BA", "BC", "BD"], "distributor"),
        (["AC", "AD", "CB", "DB"], "consolidator"),
        (["AC", "CB"], "exit"),
        (["AC", "DC", "CB", "BE", "EF", "EG"], "coordinator"),
        (["AB"], "unknown"),
        (["AB", "AB"], "unknown"),
        (["AB", "BC"], "unknown"),
        (["AB", "BA"], "unknown"),
        (["AB", "CB", "BD", "BE"], "unknown"),
        (["BB", "CB"], "unknown"),
    ],
)
def test_directional_roles_and_uncertainty(edges, role):
    inputs = load_spectra_inputs(**_case(edges))
    proposal = propose_roles(inputs)["B"]
    assert proposal.role == role
    assert 0 <= proposal.confidence <= 1
    assert (proposal.confidence == 0) == (role == "unknown")
    assert proposal.reason
    assert proposal.evidence[0].run_id == "run-01"
    assert proposal.evidence[0].currency == "INR"
    assert proposal.evidence[0].evidence_ids == ("ev-01",)
    if role != "unknown":
        assert set(proposal.evidence[0].transaction_ids) == {
            transaction.transaction_id for transaction in inputs.observed_transfers
        }


def test_reconvergence_requires_prior_branches():
    inputs = load_spectra_inputs(**_case(["CB", "DB", "AC", "AD"]))
    assert propose_roles(inputs)["B"].role == "collector"


def test_limited_exposure_requires_multiple_payers_and_only_one_attributed_neighbor():
    inputs = load_spectra_inputs(**_case(["AC", "CB", "DB", "EB"], [100, 0, 0, 0]))
    proposal = propose_roles(inputs)["B"]
    assert proposal.role == "bystander"
    assert proposal.confidence == pytest.approx(2 / 3)
    assert "tx-01" in proposal.evidence[0].transaction_ids

    sparse = load_spectra_inputs(**_case(["AC", "CB"], [100, 0]))
    assert propose_roles(sparse)["B"].role == "unknown"


@pytest.mark.parametrize(
    ("amount", "sent_at", "expected"),
    [
        (80, "2026-01-01T10:05:00Z", "pass_through"),
        (79, "2026-01-01T10:05:00Z", "unknown"),
        (100, "2026-01-01T10:05:00.000001Z", "unknown"),
    ],
)
def test_linked_forwarding_thresholds(amount, sent_at, expected):
    payload = _case(["AB", "BC"])
    payload["transactions"][1]["timestamp"] = sent_at
    payload["graph"]["as_of"] = payload["snapshot"]["as_of"] = sent_at
    inputs = load_spectra_inputs(**payload)
    links = [HoldingLink("run-01", "al-01", "al-02", amount)]
    proposal = propose_roles(inputs, holding_links=links)["B"]
    assert proposal.role == expected
    assert proposal.confidence == (0.8 if expected == "pass_through" else 0)


def test_weak_attribution_and_partial_results_abstain():
    payload = _case(["AB", "CB"], [50, 50])
    proposal = propose_roles(load_spectra_inputs(**payload))["B"]
    assert proposal.role == "collector"
    assert proposal.confidence == 0.5
    payload["allocations"][0]["amount_minor"] = 49
    assert propose_roles(load_spectra_inputs(**payload))["B"].role == "unknown"
    payload["allocations"][0]["amount_minor"] = 100
    payload["results"][0]["budget_exhausted"] = True
    assert propose_roles(load_spectra_inputs(**payload))["B"].role == "unknown"


def test_conflicting_runs_retain_both_explanations_and_original_score():
    payload = _case(["AB", "CB", "BD", "BE"], [100, 100, 0, 0])
    payload["requests"].append(payload["requests"][0] | {"run_id": "run-02"})
    payload["results"].append(payload["results"][0] | {"run_id": "run-02"})
    for index, allocation in enumerate(payload["allocations"].copy(), start=3):
        payload["allocations"].append(allocation | {
            "run_id": "run-02", "transaction_id": f"tx-{index:02}"
        })
    inputs = load_spectra_inputs(**payload)
    original = deepcopy(inputs)
    proposal = propose_roles(inputs)["B"]

    assert inputs == original
    assert proposal.role == "unknown"
    assert proposal.confidence == 0
    assert [entry.role for entry in proposal.evidence] == ["collector", "distributor"]
    payload["requests"].reverse()
    assert propose_roles(load_spectra_inputs(**payload))["B"] == proposal


def test_conflicting_currencies_and_missing_reconstruction_abstain():
    payload = _case(["AB", "CB", "BD", "BE"])
    for rows in (payload["transactions"], payload["allocations"]):
        for row in rows[2:]:
            row["currency"] = "USD"
    proposal = propose_roles(load_spectra_inputs(**payload))["B"]
    assert proposal.role == "unknown"
    assert [(entry.currency, entry.role) for entry in proposal.evidence] == [
        ("INR", "collector"), ("USD", "distributor")
    ]
    payload.update(requests=[], results=[], allocations=[])
    assert propose_roles(load_spectra_inputs(**payload))["B"].role == "unknown"


def test_split_allocation_is_one_edge_and_keeps_the_same_role():
    payload = _case(["AC", "DC", "CB", "BE", "EF", "EG"])
    expected = propose_roles(load_spectra_inputs(**payload))["B"]
    payload["allocations"][2]["amount_minor"] = 40
    payload["allocations"].append(
        payload["allocations"][2] | {"allocation_id": "split", "amount_minor": 60}
    )
    payload["results"][0]["allocation_ids"].insert(0, "split")
    assert propose_roles(load_spectra_inputs(**payload))["B"] == expected


def test_isolated_ring_member_and_unallocated_activity_have_no_role():
    payload = _case(["AB", "CB"], [0, 0])
    payload["graph"]["account_ids"].append("D")
    payload["candidate_ring"]["account_ids"].append("D")
    proposals = propose_roles(load_spectra_inputs(**payload))
    for account_id in ("B", "D"):
        assert proposals[account_id].role == "unknown"
        assert proposals[account_id].confidence == 0


def test_earlier_snapshot_ignores_later_reversals_outside_the_graph():
    payload = _case(["AB", "CB"])
    expected = propose_roles(load_spectra_inputs(**payload))
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": "later",
        "source_account_id": "B",
        "destination_account_id": "A",
        "timestamp": "2026-01-02T10:00:00Z",
    })
    assert propose_roles(load_spectra_inputs(**payload)) == expected


def test_rapid_forwarding_with_multiple_senders_is_ambiguous():
    payload = _case(["AB", "CB", "BD"], [50, 50, 100])
    links = [
        HoldingLink("run-01", "al-01", "al-03", 50),
        HoldingLink("run-01", "al-02", "al-03", 50),
    ]
    proposal = propose_roles(load_spectra_inputs(**payload), holding_links=links)["B"]
    assert proposal.role == "unknown"
    assert "overlaps" in proposal.reason
