import json
import os
import subprocess
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from stratum_intelligence.genome.pipeline import replay_fixture as replay_genome_fixture
from stratum_intelligence.nexus.network_links import build_observed_links
from stratum_intelligence.nexus.operation_graph import build_operation_graph
from stratum_intelligence.nexus.pipeline import build_nexus_handoff, replay_fixture, run_nexus_handoff
from stratum_intelligence.nexus.shared_entities import IdentifierAssociation, SharedNetworkLink
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads


FIXTURES = Path(__file__).with_name("fixtures")
INPUT = FIXTURES / "nexus-handoff-inputs.json"
SCHEMAS = FIXTURES.resolve().parents[3] / "contracts/schemas/v1/intelligence"
COMMAND = [sys.executable, "-B", "-m", "stratum_intelligence.nexus.pipeline"]


def _input():
    return json.loads(INPUT.read_bytes())


def test_exports_v1_links_and_operations_with_original_evidence_ids():
    handoff = replay_fixture(_input())
    links = handoff.network_link_records()
    records = handoff.operation_records()
    for name, rows in [("network-link", links), ("operation", records)]:
        validator = Draft202012Validator(json.loads((SCHEMAS / f"{name}.schema.json").read_bytes()))
        for row in rows:
            validator.validate(row)

    assert [(row["source_ring_id"], row["target_ring_id"], row["kind"], row["evidence_ids"]) for row in links] == [
        ("a", "b", "shared_identifier", ["ev-endpoint-a", "ev-endpoint-b"]),
        ("a", "related", "similarity", []),
        ("b", "a", "observed_transfer", []),
    ]
    assert [row["ring_ids"] for row in records] == [["a", "b", "c", "d"], ["e", "f"]]
    assert records[0]["evidence_ids"] == ["ev-context-c", "ev-context-d", "ev-endpoint-a", "ev-endpoint-b"]
    assert records[1]["evidence_ids"] == []
    assert handoff.operations[0].transaction_ids == ("tx-ba", "tx-ch")
    assert len(handoff.operations[0].similarity_context) == 2
    assert handoff.graph.observed.ambiguous_transfers[0].transfer.transaction_id == "tx-xd"


def test_snapshot_handoff_accepts_worker_inputs_and_preserves_operation_provenance():
    payload = _input()
    expected = replay_fixture(payload)
    result = run_nexus_handoff(
        snapshot=payload["snapshot"], graph=payload["graph"],
        candidate_rings=reversed(payload["candidate_rings"]), transactions=reversed(payload["transactions"]),
        requests=reversed(payload["requests"]), evidence=reversed(payload["evidence"]),
        identifier_associations=(IdentifierAssociation(**row) for row in reversed(payload["identifier_associations"])),
        similarity_leads=(edge.evidence for edge in reversed(expected.graph.edges) if edge.kind == "similarity"),
        review_at=payload["review_at"],
    )
    assert result == expected
    assert result.operation_records() == expected.operation_records()
    assert result.network_link_records() == expected.network_link_records()
    operation = result.operations[0]
    assert operation.snapshot_id == payload["snapshot"]["snapshot_id"]
    assert operation.transaction_ids == ("tx-ba", "tx-ch")
    shared_edge, = [
        edge for edge in operation.supporting_edges
        if isinstance(edge.evidence, SharedNetworkLink) and edge.source.ring_id == "c"
    ]
    transaction, = shared_edge.evidence.transactions
    assert [item.run_id for item in transaction.source_evidence] == ["run-c"]
    assert [item.run_id for item in transaction.target_evidence] == ["run-d"]


def test_snapshot_handoff_uses_only_evidence_observed_by_the_snapshot_cutoff():
    payload = _input()
    payload["evidence"][1]["observed_at"] = "2026-01-10T10:00:00.0000001Z"
    result = run_nexus_handoff(
        snapshot=payload["snapshot"], graph=payload["graph"],
        candidate_rings=payload["candidate_rings"], transactions=payload["transactions"],
        requests=payload["requests"], evidence=payload["evidence"], review_at=payload["review_at"],
    )
    assert [row["ring_ids"] for row in result.operation_records()] == [["a", "b", "c"], ["e", "f"]]
    assert all(row["evidence_ids"] == [] for row in result.operation_records())

    historical_leads = [edge.evidence for edge in replay_fixture(_input()).graph.edges if edge.kind == "similarity"]
    history_only = run_nexus_handoff(
        snapshot=payload["snapshot"], graph=payload["graph"] | {"transaction_ids": []},
        candidate_rings=payload["candidate_rings"][:1], transactions=[],
        similarity_leads=historical_leads, review_at=payload["review_at"],
    )
    assert [row["kind"] for row in history_only.network_link_records()] == ["similarity"]
    assert history_only.operation_records() == []


def test_export_checks_the_schema_even_when_called_with_a_modified_handoff():
    handoff = replay_fixture(_input())
    invalid_operation = replace(handoff.operations[0], operation_id="")
    invalid = replace(handoff, operations=(invalid_operation,))
    with pytest.raises(ValidationError):
        invalid.operation_records()


def test_replay_keeps_historical_and_review_cutoffs_separate():
    payload = _input()
    reviewed = replay_fixture(payload)
    del payload["review_at"]
    at_snapshot = replay_fixture(payload)
    assert at_snapshot.operation_records() == reviewed.operation_records()
    assert at_snapshot.network_link_records() == [
        row for row in reviewed.network_link_records() if row["kind"] != "similarity"
    ]
    leads = [edge.evidence for edge in reviewed.graph.edges if edge.kind == "similarity"]
    assert [(lead.target.snapshot_id, lead.target.run_id, lead.shared_descriptors) for lead in leads] == [
        ("synthetic-earlier", "older-run", ("density",)),
        ("synthetic-other", "other-run", ("density", "burstiness")),
    ]
    assert leads[0].score > leads[1].score


def test_nexus_accepts_the_existing_genome_handoff():
    payload = json.loads((FIXTURES / "genome-handoff-inputs.json").read_bytes())
    genome = replay_genome_fixture(payload)
    query = genome.query.comparison_vector
    spectra = payload["query"]["spectra"]
    network = build_observed_links(
        snapshot=spectra["snapshot"], graph=spectra["graph"],
        candidate_rings=[spectra["candidate_ring"]], transactions=spectra["transactions"],
    )
    leads = build_similarity_leads(genome.query, genome.candidates, available_at=genome.available_at)
    handoff = build_nexus_handoff(build_operation_graph(
        network, similarity_leads=leads,
        review_at=genome.available_at[query.ring_id, query.snapshot_id, query.run_id],
    ))
    records = handoff.network_link_records()
    assert {row["target_ring_id"] for row in records} == {"earlier-chain", "earlier-fan"}
    assert all(row["kind"] == "similarity" for row in records)
    assert handoff.operation_records() == []


def test_cli_replays_byte_for_byte_after_reordering_and_keeps_review_context(tmp_path):
    payload = _input()
    for key in ("candidate_rings", "transactions", "requests", "evidence", "identifier_associations", "fingerprints"):
        payload[key].reverse()
    for ring in payload["candidate_rings"]:
        ring["account_ids"].reverse()
    payload["graph"]["account_ids"].reverse()
    payload["graph"]["transaction_ids"].reverse()
    reordered = tmp_path / "nexus-reordered.json"
    reordered.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    before = deepcopy(payload)
    handoff = replay_fixture(payload)
    assert payload == before

    original = subprocess.check_output([*COMMAND, str(INPUT)], env=os.environ | {"PYTHONHASHSEED": "2"})
    assert original == subprocess.check_output(
        [*COMMAND, str(reordered)], env=os.environ | {"PYTHONHASHSEED": "13"},
    )
    output = json.loads(original)
    assert output["network_links"] == handoff.network_link_records()
    assert output["operations"] == handoff.operation_records()
    review = output["review"]
    assert [item["ring"]["ring_id"] for item in review["connections"]["bridge_rings"]] == ["b", "c"]
    assert [item["account_id"] for item in review["connections"]["common_account_endpoints"]] == ["H"]
    observed, = [edge for edge in review["edges"] if edge["kind"] == "observed_transfer"]
    transfer, = observed["evidence"]["transfers"]
    assert (transfer["transaction_id"], transfer["currency"], transfer["amount_minor"]) == ("tx-ba", "INR", 250)


def test_cli_rejects_out_of_scope_evidence_without_emitting_records(tmp_path):
    payload = _input()
    payload["evidence"][0]["transaction_ids"] = ["not-in-graph"]
    path = tmp_path / "nexus-invalid.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    result = subprocess.run([*COMMAND, str(path)], capture_output=True)
    assert result.returncode != 0
    assert result.stdout == b""
    assert b"references a transaction outside the selected graph" in result.stderr
