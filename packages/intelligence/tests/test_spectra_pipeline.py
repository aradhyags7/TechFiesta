import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


FIXTURES = Path(__file__).resolve().parent / "fixtures"
HANDOFF = FIXTURES / "spectra-aegis-inputs.json"
EXPECTED = FIXTURES / "spectra-aegis-roles.json"
SCHEMA = FIXTURES.parents[3] / "contracts/schemas/v1/intelligence/account-role.schema.json"


def test_handoff_matches_fixture_and_preserves_evidence():
    payload = json.loads(HANDOFF.read_bytes())
    original = deepcopy(payload)
    result = run_spectra(payload)
    records = result.account_roles()

    assert payload == original
    assert records == json.loads(EXPECTED.read_bytes())
    assert result.inputs.candidate_score == original["candidate_ring"]["score"]
    validator = Draft202012Validator(json.loads(SCHEMA.read_bytes()))
    for record in records:
        validator.validate(record)
        assert record["snapshot_id"] == result.inputs.snapshot_id
        assert record["ring_id"] == result.inputs.ring_id
        proposal = result.proposals[record["account_id"]]
        assert proposal.reason
        assert proposal.evidence[0].evidence_ids == ("ev-03",)
        assert proposal.evidence[0].run_id == "run-03"
    assert "tx-03" in result.proposals["M"].evidence[0].transaction_ids
    assert "tx-06" in result.proposals["L"].evidence[0].transaction_ids


def test_input_order_does_not_change_handoff():
    payload = json.loads(HANDOFF.read_bytes())
    payload["candidate_ring"]["account_ids"].reverse()
    payload["graph"]["transaction_ids"].reverse()
    payload["transactions"].reverse()
    payload["allocations"].reverse()
    payload["results"][0]["allocation_ids"].reverse()

    assert run_spectra(payload).account_roles() == json.loads(EXPECTED.read_bytes())


def test_partial_competing_run_preserves_unknown_and_per_run_evidence():
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    link = HoldingLink("run-01", "al-01", "al-02", 75)
    result = run_spectra(payload, holding_links=[link])

    assert [role["role"] for role in result.account_roles()] == ["unknown", "unknown"]
    assert [item.role for item in result.proposals["B"].evidence] == [
        "pass_through", "unknown"
    ]
    assert [run.budget_exhausted for run in result.inputs.hypotheses] == [False, True]


def test_pipeline_rejects_invalid_schema_and_reference():
    payload = json.loads(HANDOFF.read_bytes())
    payload["transactions"][0]["timestamp"] = "2026-02-30T10:00:00Z"
    with pytest.raises(ValidationError, match="date-time"):
        run_spectra(payload)

    payload = json.loads(HANDOFF.read_bytes())
    payload["results"][0]["snapshot_id"] = "other"
    with pytest.raises(ValueError, match="another snapshot"):
        run_spectra(payload)


def test_command_reproduces_the_handoff_and_rejects_extra_labels(tmp_path):
    command = [sys.executable, "-B", "-m", "stratum_intelligence.spectra.pipeline"]
    first = subprocess.check_output([*command, str(HANDOFF)])
    second = subprocess.check_output([*command, str(HANDOFF)])
    assert first == second
    assert json.loads(first) == json.loads(EXPECTED.read_bytes())

    payload = json.loads(HANDOFF.read_bytes())
    payload["transactions"][0]["planted_role"] = "collector"
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    failure = subprocess.run([*command, str(invalid)], capture_output=True)
    assert failure.returncode != 0
    assert failure.stdout == b""
    assert b"planted_role" in failure.stderr
