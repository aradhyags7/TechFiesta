import json
from pathlib import Path

import pytest

from stratum_intelligence.aegis.pipeline import run_aegis
from stratum_intelligence.spectra.native_paths import NativeManifest, NativePath
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink, collect_holding_samples


FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture
def snapshot_payload():
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    incoming, outgoing = payload["transactions"]
    incoming["transaction_id"] = "z-in"
    outgoing["transaction_id"] = "a-out"
    payload["transactions"] += [
        outgoing | {"transaction_id": "b-out", "destination_account_id": "D", "amount_minor": 25},
        outgoing | {"transaction_id": "c-out", "destination_account_id": "E", "amount_minor": 40},
    ]
    payload["graph"]["account_ids"] += ["D", "E"]
    payload["graph"]["transaction_ids"] = ["a-out", "b-out", "c-out", "z-in"]
    for request in payload["requests"]:
        request["seed_transaction_ids"] = ["z-in"]
    for allocation in payload["allocations"]:
        if allocation["transaction_id"] == "tx-01":
            allocation["transaction_id"] = "z-in"
        else:
            allocation.update(transaction_id="a-out", amount_minor=50)
    payload["allocations"].append({
        "schema_version": "1.0.0", "allocation_id": "al-03", "run_id": "run-01",
        "transaction_id": "b-out", "currency": "INR", "amount_minor": 25,
    })
    payload["results"][1]["allocation_ids"].append("al-03")
    return payload


@pytest.fixture
def native_output():
    return json.loads((FIXTURES / "afce-ordered-paths.json").read_bytes())


def test_ordered_paths_and_alternatives_remain_separate_in_the_intelligence_handoff(snapshot_payload, native_output):
    source = NativeManifest(**native_output)
    spectra = run_spectra(snapshot_payload, native_manifests=[source])
    native, = spectra.native_paths
    assert (native.run_id, native.manifest_sha256) == ("run-01", source.manifest_sha256)
    winner, alternative = native.leads
    assert winner.paths == (NativePath(("z-in", "a-out"), 50), NativePath(("z-in", "b-out"), 25))
    assert alternative.paths == (NativePath(("z-in", "c-out"), 40),)
    assert (winner.evidence_id, alternative.evidence_id) == ("ev-01", "ev-alternative")
    assert spectra.holding_links == (HoldingLink("run-01", "al-01", "al-02", 50), HoldingLink("run-01", "al-01", "al-03", 25))
    assert sum(item.link.amount_minor for item in collect_holding_samples(spectra.inputs, holding_links=spectra.holding_links)) == 75
    selected = [row for row in run_aegis(spectra).assessments if row.exposure.account_id == "B"]
    assert [row.behavior.participation.rapid_forwarded_minor for row in selected] == [75, None]
    assert selected[0].exposure.evidence_ids == ("ev-01",)
    for key in ("transactions", "requests", "results", "allocations"):
        snapshot_payload[key].reverse()
    assert run_spectra(snapshot_payload, native_manifests=[source]).native_paths == (native,)


@pytest.mark.parametrize(("failure", "message"), [
    ("direction", "not connected in its supplied direction"),
    ("transition", "transitions do not match"),
    ("missing_transfer", "outside the selected graph"),
    ("wrong_run", "does not match the selected run and snapshot"),
    ("wrong_snapshot", "does not match the selected run and snapshot"),
    ("missing_winner", "missing published winners"),
    ("wrong_evidence", "winner does not match"),
])
def test_invalid_native_paths_cannot_supply_holding_links(snapshot_payload, native_output, failure, message):
    manifest = native_output["manifest"]
    first = manifest["leads"][0]
    if failure == "direction":
        first["paths"][0][0].reverse()
    elif failure == "transition":
        first["support"]["transitions"][0]["amount_minor"] -= 1
    elif failure == "missing_transfer":
        first["paths"][0][0][1] = "outside"
    elif failure == "wrong_run":
        manifest["context"]["run_id"] = "unknown-run"
    elif failure == "wrong_snapshot":
        manifest["context"]["snapshot_id"] = "other-snapshot"
    elif failure == "missing_winner":
        manifest["leads"].pop(0)
    else:
        first["evidence"]["evidence_id"] = "ev-unpublished"
    with pytest.raises(ValueError, match=message):
        run_spectra(snapshot_payload, native_manifests=[NativeManifest(**native_output)])


def test_manifest_cannot_be_combined_with_other_holding_links_for_its_run(snapshot_payload, native_output):
    with pytest.raises(ValueError, match="cannot both supply the same run"):
        run_spectra(
            snapshot_payload, holding_links=[HoldingLink("run-01", "al-01", "al-02", 50)],
            native_manifests=[NativeManifest(**native_output)],
        )


def test_empty_native_result_keeps_forwarding_unknown(snapshot_payload, native_output):
    snapshot_payload["results"][1].update(evidence_ids=[], allocation_ids=[])
    snapshot_payload["allocations"] = [
        row for row in snapshot_payload["allocations"] if row["run_id"] != "run-01"
    ]
    native_output["manifest"]["leads"] = []
    result = run_spectra(snapshot_payload, native_manifests=[NativeManifest(**native_output)])
    assert result.native_paths[0].leads == result.holding_links == ()
    assert all(row.behavior.participation.rapid_forwarded_minor is None for row in run_aegis(result).assessments)
