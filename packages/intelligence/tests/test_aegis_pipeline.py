import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from stratum_intelligence.aegis.pipeline import run_aegis
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


FIXTURES = Path(__file__).resolve().parent / "fixtures"
HANDOFF = FIXTURES / "spectra-aegis-inputs.json"
EVIDENCE = FIXTURES / "aegis-evidence.json"
EXPECTED = FIXTURES / "aegis-assessments.json"
SCHEMA = FIXTURES.parents[3] / "contracts/schemas/v1/intelligence/bystander-assessment.schema.json"
COMMAND = [sys.executable, "-B", "-m", "stratum_intelligence.aegis.pipeline", "--evidence", str(EVIDENCE)]


@pytest.fixture
def payload():
    return json.loads(HANDOFF.read_bytes())


@pytest.fixture
def evidence():
    return json.loads(EVIDENCE.read_bytes())


def test_referenced_evidence_must_resolve_before_export(payload):
    result = run_aegis(run_spectra(payload))

    with pytest.raises(ValueError, match="missing evidence ev-03 for AFCE run run-03"):
        result.bystander_assessments()
    with pytest.raises(ValueError, match="missing evidence ev-03 for AFCE run run-03"):
        result.review_handoff()


@pytest.mark.parametrize(("change", "error"), [
    ({"run_id": "other-run"}, "belongs to AFCE run other-run, expected run-03"),
    ({"observed_at": "2026-01-01T10:06:00.0000001Z"}, "after the selected snapshot cutoff"),
    ({"transaction_ids": ["tx-missing"]}, "outside the selected graph"),
    ({"observed_at": "2026-01-01T10:04:59Z"}, "predates transaction tx-06"),
])
def test_export_rejects_evidence_from_the_wrong_scope(payload, evidence, change, error):
    evidence[0].update(change)
    result = run_aegis(run_spectra(payload))
    with pytest.raises(ValueError, match=error):
        result.bystander_assessments(evidence=evidence)


def test_export_rejects_ambiguous_and_invalid_evidence_records(payload, evidence):
    result = run_aegis(run_spectra(payload))
    with pytest.raises(ValueError, match="duplicate evidence ID: ev-03"):
        result.bystander_assessments(evidence=[*evidence, evidence[0] | {"run_id": "other-run"}])
    del evidence[0]["transaction_ids"]
    with pytest.raises(ValidationError, match="transaction_ids"):
        result.bystander_assessments(evidence=evidence)


def test_spectra_to_aegis_handoff_keeps_context_and_validates_all_records(payload, evidence):
    original = deepcopy(payload)
    original_evidence = deepcopy(evidence)
    result = run_aegis(run_spectra(payload))
    records = result.bystander_assessments(evidence=iter(evidence))
    assert payload == original
    assert evidence == original_evidence
    assert records == json.loads(EXPECTED.read_bytes())
    assert result.spectra.inputs.candidate_score == original["candidate_ring"]["score"]
    validator = Draft202012Validator(json.loads(SCHEMA.read_bytes()))
    for record, assessment in zip(records, result.assessments, strict=True):
        validator.validate(record)
        assert record["review_required"] is True
        assert record["exposure_minor"] == assessment.exposure.exposure_minor
        assert assessment.exposure.snapshot_id == original["snapshot"]["snapshot_id"]
        assert assessment.as_of == original["snapshot"]["as_of"]
        assert assessment.reasons and assessment.uncertainties
    merchant = result.assessments[-1]
    assert merchant.role_evidence.role == "bystander"
    assert merchant.outlook == "uncertain"
    assert merchant.behavior.current_receipt_ids == ("tx-03", "tx-04", "tx-05")
    records[0]["evidence_ids"].clear()
    assert result.bystander_assessments(evidence=evidence) == json.loads(EXPECTED.read_bytes())


def test_overlapping_runs_keep_distinct_evidence_and_verified_links(evidence):
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    link = HoldingLink("run-01", "al-01", "al-02", 75)
    result = run_aegis(run_spectra(payload, holding_links=[link]))
    overlapping_evidence = [
        evidence[0] | {
            "evidence_id": evidence_id, "run_id": run_id, "transaction_ids": transaction_ids,
            "observed_at": payload["snapshot"]["as_of"],
        }
        for run_id, evidence_id, transaction_ids in [
            ("run-02", "ev-02", ["tx-01"]), ("run-01", "ev-01", ["tx-01", "tx-02"]),
        ]
    ]
    handoff = result.review_handoff(evidence=iter(overlapping_evidence))
    records = handoff["assessments"]
    assert [
        (r["run_id"], r["account_id"], r["exposure_minor"], r["evidence_ids"])
        for r in records
    ] == [
        ("run-01", "A", 0, ["ev-01"]),
        ("run-01", "B", 75, ["ev-01"]),
        ("run-02", "A", 0, ["ev-02"]),
        ("run-02", "B", 60, ["ev-02"]),
    ]
    assert all(r["review_required"] is True for r in records)
    sender, active, _, partial = result.assessments
    assert sender.exposure.exposure_ratio is None
    assert active.behavior.participation.forwarding_links == (link,)
    assert active.outlook == "possible_participant"
    assert partial.exposure.budget_exhausted
    assert partial.outlook == "uncertain"
    explanations = handoff["explanations"]
    for record, row, assessment in zip(records, explanations, result.assessments, strict=True):
        assert {key: row[key] for key in ("account_id", "run_id", "currency")} == {
            key: record[key] for key in ("account_id", "run_id", "currency")
        }
        assert row["snapshot_id"] == payload["snapshot"]["snapshot_id"]
        assert row["ring_id"] == payload["candidate_ring"]["ring_id"]
        assert tuple(reason["text"] for reason in row["reasons"]) == assessment.reasons
        assert tuple(reason["text"] for reason in row["uncertainties"]) == assessment.uncertainties
    assert "high_exposure_rapid_forwarding" in {item["code"] for item in explanations[1]["reasons"]}
    assert "incomplete_reconstruction" in {item["code"] for item in explanations[3]["uncertainties"]}
    assert "verified_rapid_forwarding" not in {item["code"] for item in explanations[3]["reasons"]}


def test_currency_split_is_stable_without_evidence_ids(payload):
    payload["transactions"][0]["currency"] = "USD"
    payload["allocations"][0]["currency"] = "USD"
    payload["results"][0]["evidence_ids"] = []
    records = run_aegis(run_spectra(payload)).bystander_assessments()
    assert [
        (r["currency"], r["exposure_minor"]) for r in records if r["account_id"] == "B"
    ] == [("INR", 75), ("USD", 75)]
    assert all(r["evidence_ids"] == [] for r in records)
    payload["transactions"].reverse()
    payload["allocations"].reverse()
    payload["candidate_ring"]["account_ids"].reverse()
    assert run_aegis(run_spectra(payload)).bystander_assessments() == records


def test_absent_reconstruction_exports_no_records(payload):
    payload.update(requests=[], results=[], allocations=[])
    assert run_aegis(run_spectra(payload)).bystander_assessments() == []
    assert run_aegis(run_spectra(payload)).review_handoff() == {"assessments": [], "explanations": []}


def test_total_above_v1_limit_fails_without_partial_output(payload, evidence, tmp_path):
    # L already has 5 attributed units. Both input amounts fit individually.
    maximum = 9007199254740991
    payload["transactions"][-1]["amount_minor"] = maximum
    extra = payload["allocations"][-1] | {
        "allocation_id": "al-04", "transaction_id": "tx-07", "amount_minor": maximum - 5,
    }
    payload["allocations"].append(extra)
    payload["results"][0]["allocation_ids"].append("al-04")
    records = run_aegis(run_spectra(payload)).bystander_assessments(evidence=evidence)
    assert records[1]["exposure_minor"] == maximum
    extra["amount_minor"] += 1
    result = run_aegis(run_spectra(payload))
    assert result.assessments[1].exposure.exposure_minor == maximum + 1
    with pytest.raises(ValidationError) as error:
        result.bystander_assessments(evidence=evidence)
    assert list(error.value.path) == ["exposure_minor"]
    invalid = tmp_path / "overflow.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    failure = subprocess.run([*COMMAND, str(invalid)], capture_output=True)
    assert failure.returncode != 0
    assert failure.stdout == b""
    assert b"exposure_minor" in failure.stderr


def test_command_reproduces_fixture_and_rejects_future_transactions(payload, tmp_path):
    output = subprocess.check_output([*COMMAND, str(HANDOFF)])
    assert json.loads(output) == json.loads(EXPECTED.read_bytes())
    payload["transactions"][0]["timestamp"] = "2026-01-01T10:06:01Z"
    invalid = tmp_path / "future.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    failure = subprocess.run([*COMMAND, str(invalid)], capture_output=True)
    assert failure.returncode != 0
    assert failure.stdout == b""
    assert b"after the graph cutoff" in failure.stderr


def test_command_rejects_an_unresolved_reference_without_output(payload, tmp_path):
    payload["results"][0]["evidence_ids"].append("ev-missing")
    invalid = tmp_path / "missing-evidence.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    failure = subprocess.run([*COMMAND, str(invalid), "--include-reasons"], capture_output=True)
    assert failure.returncode != 0
    assert failure.stdout == b""
    assert b"missing evidence ev-missing for AFCE run run-03" in failure.stderr


def test_cli_can_include_coded_reasons_without_changing_v1_assessments(payload, evidence):
    output = json.loads(subprocess.check_output([*COMMAND, str(HANDOFF), "--include-reasons"]))
    assert output == run_aegis(run_spectra(payload)).review_handoff(evidence=evidence)
    assert output["assessments"] == json.loads(EXPECTED.read_bytes())
