import json
from dataclasses import asdict
from itertools import permutations
from pathlib import Path

import pytest

from stratum_intelligence.genome.motifs import MotifDescriptors, compute_motif_descriptors
from stratum_intelligence.spectra.pipeline import run_spectra


FIXTURE = Path(__file__).with_name("fixtures") / "spectra-inputs.json"
EMPTY = MotifDescriptors(0, 0, 0, 0, 0, 0, 0, 0)


def _payload(members, edges):
    payload = json.loads(FIXTURE.read_bytes())
    template = payload["transactions"][0]
    payload["candidate_ring"]["account_ids"] = list(members)
    payload["graph"]["account_ids"] = sorted(set(members) | {node for edge in edges for node in edge})
    payload["transactions"] = [
        template | {
            "transaction_id": f"edge-{index}", "source_account_id": source,
            "destination_account_id": target,
        }
        for index, (source, target) in enumerate(edges)
    ]
    payload["graph"]["transaction_ids"] = [row["transaction_id"] for row in payload["transactions"]]
    payload.update(requests=[], results=[], allocations=[])
    return payload


def _motifs(payload):
    return compute_motif_descriptors(run_spectra(payload).inputs)


@pytest.mark.parametrize("directions,expected", [
    ([], {}),
    (["AD", "BD", "CD"], {"fan_in_count": 3}),
    (["AB", "AC", "AD"], {"fan_out_count": 3}),
    (["AB", "BC", "CD"], {"two_hop_chain_count": 2, "three_hop_chain_count": 1}),
    (["AB", "BA"], {"two_cycle_count": 1}),
    (["AB", "BC", "CA"], {"two_hop_chain_count": 3, "three_cycle_count": 1}),
    (["AB", "BC", "CD", "DA"],
     {"two_hop_chain_count": 4, "three_hop_chain_count": 4, "four_cycle_count": 1}),
    (["AB", "AC", "AD", "BE", "CE", "DE"],
     {"fan_in_count": 3, "fan_out_count": 3, "two_hop_chain_count": 3, "split_rejoin_count": 3}),
])
def test_known_directed_shapes(directions, expected):
    assert asdict(_motifs(_payload("ABCDE", directions))) == asdict(EMPTY) | expected


def test_dense_graph_counts_overlap_and_keeps_opposite_cycle_directions():
    result = _motifs(_payload("ABCD", list(permutations("ABCD", 2))))
    assert result == MotifDescriptors(
        fan_in_count=12,
        fan_out_count=12,
        two_hop_chain_count=24,
        three_hop_chain_count=24,
        two_cycle_count=6,
        three_cycle_count=8,
        four_cycle_count=6,
        split_rejoin_count=12,
    )


def test_two_return_paths_sharing_an_intermediate_do_not_form_a_four_cycle():
    result = _motifs(_payload("ABC", ["AB", "BA", "BC", "CB"]))
    assert result.two_cycle_count == 2
    assert result.two_hop_chain_count == 2
    assert result.three_hop_chain_count == result.four_cycle_count == 0


def test_counts_are_invariant_to_account_labels_payments_and_input_order():
    directions = ["AB", "AC", "BD", "CD", "DA"]
    expected = _motifs(_payload("ABCD", directions))
    assert expected.three_cycle_count == 2
    assert expected.split_rejoin_count == 1
    payload = _payload("ABCD", [*directions, "AB", "AA", "AX", "XB"])
    payload["transactions"][len(directions)]["currency"] = "USD"
    names = {"A": "W", "B": "Z", "C": "T", "D": "Q", "X": "unrelated"}
    for field in ("graph", "candidate_ring"):
        payload[field]["account_ids"] = [
            names[account] for account in reversed(payload[field]["account_ids"])
        ]
    for transfer in payload["transactions"]:
        for key in ("source_account_id", "destination_account_id"):
            transfer[key] = names[transfer[key]]
    payload["transactions"].reverse()
    payload["graph"]["transaction_ids"].reverse()
    assert _motifs(payload) == expected


def test_motifs_use_only_selected_snapshot_edges_and_ignore_afce_hypotheses():
    payload = json.loads(FIXTURE.read_bytes())
    payload["candidate_ring"]["account_ids"].append("C")
    expected = _motifs(payload)
    assert expected.two_hop_chain_count == 1
    payload.update(requests=[], results=[], allocations=[])
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": "future", "source_account_id": "C", "destination_account_id": "A",
        "timestamp": "2026-01-01T10:05:01Z",
    })
    assert _motifs(payload) == expected
    payload["graph"]["transaction_ids"].append("future")
    with pytest.raises(ValueError, match="after the graph cutoff"):
        _motifs(payload)
