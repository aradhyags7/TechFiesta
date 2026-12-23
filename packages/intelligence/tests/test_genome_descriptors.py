import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.genome.descriptors import compute_structural_descriptors
from stratum_intelligence.spectra.pipeline import run_spectra


FIXTURES = Path(__file__).with_name("fixtures")


def _fixture(name):
    return json.loads((FIXTURES / name).read_bytes())


def test_structural_descriptors_count_only_edges_between_ring_members():
    payload = _fixture("spectra-aegis-inputs.json")
    original = deepcopy(payload)
    result = compute_structural_descriptors(run_spectra(payload).inputs)

    assert payload == original
    assert result.account_count == 3
    assert result.directed_edge_count == 2
    assert result.density == pytest.approx(2 / 6)
    assert result.in_degree_histogram == (1, 2)
    assert result.out_degree_histogram == (2, 0, 1)
    assert (result.source_count, result.sink_count, result.isolated_count) == (1, 2, 0)
    assert (result.branching_in_count, result.branching_out_count) == (0, 1)
    assert result.layer_count == 2


def _topology_fixture():
    payload = _fixture("spectra-inputs.json")
    members = ["A", "B", "C", "D", "E", "F"]
    directions = [
        ("A", "B"), ("A", "C"), ("B", "D"), ("C", "D"), ("D", "E"), ("E", "D"),
        ("A", "B"), ("D", "D"), ("X", "F"), ("A", "X"),
    ]
    template = payload["transactions"][0]
    payload["candidate_ring"]["account_ids"] = members
    payload["graph"]["account_ids"] = [*members, "X"]
    payload["transactions"] = [
        template | {
            "transaction_id": f"edge-{index}", "source_account_id": source,
            "destination_account_id": target, "currency": "USD" if index == 6 else "INR",
        }
        for index, (source, target) in enumerate(directions)
    ]
    payload["graph"]["transaction_ids"] = [tx["transaction_id"] for tx in payload["transactions"]]
    payload.update(requests=[], results=[], allocations=[])
    return payload


def test_branches_cycles_and_duplicate_payments_have_expected_structure():
    result = compute_structural_descriptors(run_spectra(_topology_fixture()).inputs)
    assert result.account_count == 6
    assert result.directed_edge_count == 6
    assert result.density == pytest.approx(0.2)
    assert result.in_degree_histogram == (2, 3, 0, 1)
    assert result.out_degree_histogram == (1, 4, 1)
    assert (result.source_count, result.sink_count, result.isolated_count) == (1, 0, 1)
    assert (result.branching_in_count, result.branching_out_count) == (1, 1)
    assert result.layer_count == 3


def test_descriptor_values_are_invariant_to_ring_account_renaming_and_input_order():
    payload = _topology_fixture()
    expected = compute_structural_descriptors(run_spectra(payload).inputs)
    names = {account: f"new-{i}" for i, account in enumerate(reversed(payload["graph"]["account_ids"]))}
    for field in ("graph", "candidate_ring"):
        payload[field]["account_ids"] = [names[account] for account in reversed(payload[field]["account_ids"])]
    payload["candidate_ring"]["ring_id"] = "renamed-ring"
    for transaction in payload["transactions"]:
        for field in ("source_account_id", "destination_account_id"):
            transaction[field] = names[transaction[field]]
    payload["transactions"].reverse()
    payload["graph"]["transaction_ids"].reverse()
    assert compute_structural_descriptors(run_spectra(payload).inputs) == expected


@pytest.mark.parametrize("members,density,layers", [
    ([], None, 0), (["F"], None, 1), (["F", "B"], 0.0, 1),
])
def test_empty_and_isolated_ring_members_remain_well_defined(members, density, layers):
    payload = _topology_fixture()
    payload["candidate_ring"]["account_ids"] = members
    result = compute_structural_descriptors(run_spectra(payload).inputs)
    expected_histogram = (len(members),) if members else ()
    assert result.directed_edge_count == 0
    assert result.in_degree_histogram == result.out_degree_histogram == expected_histogram
    assert result.isolated_count == len(members)
    assert result.density == density
    assert result.layer_count == layers


def test_observed_structure_is_independent_of_afce_alternatives_and_future_activity():
    payload = _fixture("spectra-inputs.json")
    expected = compute_structural_descriptors(run_spectra(payload).inputs)
    assert expected.directed_edge_count == 1
    payload.update(requests=[], results=[], allocations=[])
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": "future", "source_account_id": "B", "destination_account_id": "A",
        "timestamp": "2026-01-01T10:05:01Z",
    })
    assert compute_structural_descriptors(run_spectra(payload).inputs) == expected
    payload["graph"]["transaction_ids"].append("future")
    with pytest.raises(ValueError, match="after the graph cutoff"):
        run_spectra(payload)
