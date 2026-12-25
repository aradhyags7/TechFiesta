import json
import subprocess
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from stratum_intelligence.genome.fingerprint import DESCRIPTOR_NAMES
from stratum_intelligence.genome.pipeline import descriptor_metadata, fingerprint_record, load_fingerprint, replay_fixture
from stratum_intelligence.genome.similarity import cosine_similarity, rank_similar


FIXTURES = Path(__file__).with_name("fixtures")
INPUT = FIXTURES / "genome-handoff-inputs.json"
EXPECTED = FIXTURES / "genome-handoff-output.json"
SCHEMA = FIXTURES.resolve().parents[3] / "contracts/schemas/v1/intelligence/fingerprint.schema.json"
COMMAND = [sys.executable, "-B", "-m", "stratum_intelligence.genome.pipeline"]


def _input():
    return json.loads(INPUT.read_bytes())


@pytest.fixture
def handoff():
    return replay_fixture(_input())


def test_v1_fingerprints_match_fixture_and_fit_uses_only_calibration_cases(handoff):
    expected = json.loads(EXPECTED.read_bytes())
    records = handoff.fingerprint_records()
    assert records == expected["fingerprints"]
    assert handoff.profile.reference_ids == (
        ("calibration-chain", "snap-calibration-chain"), ("calibration-fan", "snap-calibration-fan"),
    )
    validator = Draft202012Validator(json.loads(SCHEMA.read_bytes()))
    for record in records:
        validator.validate(record)
        assert len(record["vector"]) == 110
        assert record.keys() == {"schema_version", "ring_id", "snapshot_id", "descriptor_version", "vector"}
    assert [match.candidate_key[0] for match in handoff.matches] == ["earlier-chain", "earlier-fan"]
    assert [match.shared_dimensions for match in handoff.matches] == [51, 46]
    assert [match.score for match in handoff.matches] == [1, pytest.approx(0.778137095066691)]


def test_serialized_mask_and_scope_round_trip_without_fabricating_raw_descriptors(handoff):
    original = handoff.query
    record = json.loads(json.dumps(fingerprint_record(original, profile=handoff.profile)))
    decoded = load_fingerprint(
        record, profile=handoff.profile, as_of=original.raw.as_of, run_id=original.raw.run_id,
    )
    assert decoded == original.comparison_vector
    assert fingerprint_record(decoded, profile=handoff.profile) == record
    assert decoded.descriptor_names == DESCRIPTOR_NAMES
    measured = DESCRIPTOR_NAMES.index("three_cycle_count")
    missing = DESCRIPTOR_NAMES.index("burstiness")
    assert decoded.values[measured] == 0
    assert decoded.values[missing] is None
    assert record["vector"][55 + measured] == 1
    assert record["vector"][55 + missing] == 0
    for candidate in handoff.candidates:
        result = cosine_similarity(original, candidate)
        stored_result = cosine_similarity(decoded, candidate)
        assert stored_result == result
    restored_candidates = [
        load_fingerprint(
            fingerprint_record(candidate, profile=handoff.profile),
            profile=handoff.profile, as_of=candidate.raw.as_of, run_id=candidate.raw.run_id,
        )
        for candidate in handoff.candidates
    ]
    assert rank_similar(
        decoded, restored_candidates, minimum_shared=20, available_at=handoff.available_at
    ) == handoff.matches


def test_descriptor_metadata_matches_vector_order_and_fitted_units(handoff):
    profile = handoff.profile
    metadata = descriptor_metadata(profile)
    assert metadata["descriptor_version"] == handoff.fingerprint_records()[0]["descriptor_version"]
    assert metadata["currency"] == profile.currency
    features = metadata["features"]
    assert len(features) == 110
    values, flags = features[:55], features[55:]
    assert [item["name"] for item in values] == list(DESCRIPTOR_NAMES)
    assert [item["name"] for item in flags] == [f"{name}_available" for name in DESCRIPTOR_NAMES]
    assert all((item["kind"], item["unit"], item["min"], item["max"]) == ("availability", "flag", 0, 1)
               for item in flags)
    by_name = {item["name"]: item for item in values}
    density = by_name["density"]
    assert density["raw_unit"] == "ratio" and density["max"] == 1 / density["scale"]
    gross = by_name["observed_gross_transfer_minor"]
    assert gross["raw_unit"] == "minor_units" and gross["min"] == 0 and gross["max"] is None
    position = DESCRIPTOR_NAMES.index("observed_boundary_retention_ratio")
    scales = list(profile.scales)
    scales[position] = 0.25
    retention = descriptor_metadata(replace(profile, scales=tuple(scales)))["features"][position]
    assert retention["min"] is None and retention["max"] == 4
    missing = by_name["burstiness"]
    assert missing["scale"] is missing["min"] is missing["max"] is None
    with pytest.raises(ValueError, match="does not match the Genome v1 layout"):
        descriptor_metadata(replace(profile, descriptor_names=profile.descriptor_names[::-1]))


def test_cli_can_include_metadata_without_changing_the_v1_fingerprints(handoff):
    output = json.loads(subprocess.check_output([*COMMAND, str(INPUT), "--include-metadata"]))
    assert output.pop("descriptor_metadata") == descriptor_metadata(handoff.profile)
    assert output == json.loads(EXPECTED.read_bytes())


@pytest.mark.parametrize("defect,message", [
    ("length", "55 descriptors"),
    ("flag", "flags must be zero or one"),
    ("placeholder", "conflicts with"),
    ("unsupported", "conflicts with"),
    ("nonfinite", "finite numbers"),
    ("overflow", "finite numbers"),
    ("version", "does not match its normalization profile"),
])
def test_loader_rejects_corrupt_v1_vectors(handoff, defect, message):
    query = handoff.query
    record = fingerprint_record(query, profile=handoff.profile)
    position = DESCRIPTOR_NAMES.index("burstiness")
    if defect == "length":
        record["vector"].pop()
    elif defect == "flag":
        record["vector"][55] = 0.5
    elif defect == "placeholder":
        record["vector"][position] = 2
    elif defect == "unsupported":
        record["vector"][55 + position] = 1
    elif defect == "nonfinite":
        record["vector"][0] = float("inf")
    elif defect == "overflow":
        record["vector"][0] = 10**400
    else:
        record["descriptor_version"] = "unmatched-profile"
    with pytest.raises(ValueError, match=message):
        load_fingerprint(record, profile=handoff.profile, as_of=query.raw.as_of)


def test_loader_rejects_unshared_fields_wrong_profiles_and_out_of_scope_cutoffs(handoff):
    query = handoff.query
    record = fingerprint_record(query, profile=handoff.profile)
    with pytest.raises(ValidationError, match="Additional properties"):
        load_fingerprint(record | {"run_id": query.raw.run_id}, profile=handoff.profile, as_of=query.raw.as_of)
    with pytest.raises(ValueError, match="does not match its normalization profile"):
        load_fingerprint(
            record, profile=replace(handoff.profile, currency="USD"), as_of=query.raw.as_of,
        )
    with pytest.raises(ValueError, match="precedes normalization fit cutoff"):
        load_fingerprint(record, profile=handoff.profile, as_of="2026-01-02T00:00:00Z")
    with pytest.raises(ValueError, match="does not match the Genome v1 layout"):
        load_fingerprint(
            record, profile=replace(handoff.profile, descriptor_names=DESCRIPTOR_NAMES[::-1]),
            as_of=query.raw.as_of,
        )


def test_reordered_replay_preserves_records_and_reference_ranking(handoff):
    payload = _input()
    for group in ("references", "candidates"):
        payload[group].reverse()
    for case in (*payload["references"], payload["query"], *payload["candidates"]):
        for field in ("transactions", "requests", "results", "allocations"):
            case["spectra"][field].reverse()
    original = deepcopy(payload)
    replayed = replay_fixture(payload)
    assert payload == original
    assert replayed.fingerprint_records() == handoff.fingerprint_records()
    assert replayed.matches == handoff.matches


def test_v1_handoff_rejects_ambiguous_scope_and_reference_reuse():
    payload = _input()
    payload["candidates"].append(deepcopy(payload["candidates"][0]))
    payload["candidates"][-1]["run_id"] = None
    with pytest.raises(ValueError, match="one fingerprint per ring and snapshot"):
        replay_fixture(payload)
    payload = _input()
    payload["candidates"].append(payload["references"][0])
    with pytest.raises(ValueError, match="outside the fit cohort"):
        replay_fixture(payload)


def test_cli_reproduces_handoff_and_rejects_invalid_evidence_without_output(tmp_path):
    output = subprocess.check_output([*COMMAND, str(INPUT)])
    assert output == subprocess.check_output([*COMMAND, str(INPUT)])
    assert json.loads(output) == json.loads(EXPECTED.read_bytes())

    payload = _input()
    payload["references"][0]["available_at"] = "2026-01-03T00:00:00.0000001Z"
    invalid = tmp_path / "late-reference.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    failure = subprocess.run([*COMMAND, str(invalid)], capture_output=True)
    assert failure.returncode != 0
    assert failure.stdout == b""
    assert b"reference evidence was not available within the fit window" in failure.stderr
