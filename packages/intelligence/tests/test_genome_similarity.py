import json
from dataclasses import replace
from decimal import Decimal, localcontext
from pathlib import Path
from random import Random

import pytest

from stratum_intelligence.genome.fingerprint import RawFingerprint, describe_fingerprint
from stratum_intelligence.genome.normalization import (
    NormalizedFingerprint, ReferenceFingerprint, fit_normalizer,
)
from stratum_intelligence.genome.similarity import cosine_similarity, rank_similar
from stratum_intelligence.spectra.pipeline import run_spectra


QUERY_TIME = "2026-02-01T00:00:00Z"
HISTORY_TIME = "2026-01-25T00:00:00Z"
INPUT = Path(__file__).with_name("fixtures") / "spectra-inputs.json"


def _fingerprint(ring, values, *, snapshot="history", as_of=HISTORY_TIME, run_id=None):
    raw = RawFingerprint(
        ring, snapshot, as_of, "INR", run_id,
        tuple((f"dimension-{index}", value) for index, value in enumerate(values)),
    )
    return NormalizedFingerprint(raw, "fixture-profile", tuple(values))


def test_cosine_uses_only_mutually_available_dimensions_and_keeps_real_zeros():
    left = _fingerprint("left", [3.0, 4.0, None, 100.0])
    right = _fingerprint("right", [4.0, 3.0, 1.0, None])
    result = cosine_similarity(left, right)
    assert result == cosine_similarity(right, left)
    assert result.score == pytest.approx(0.96)
    assert result.shared_dimensions == 2
    assert result.shared_fraction == 0.5

    orthogonal = cosine_similarity(
        _fingerprint("left", [0.0, 1.0]), _fingerprint("right", [1.0, 0.0])
    )
    assert orthogonal.score == 0
    assert orthogonal.shared_fraction == 1


@pytest.mark.parametrize("left,right,shared", [
    ([1.0, None], [None, 1.0], 0),
    ([0.0, 0.0], [1.0, 2.0], 2),
    ([0.0, None], [3.0, 1.0], 1),
])
def test_missing_overlap_and_zero_norm_return_no_score(left, right, shared):
    comparison = cosine_similarity(_fingerprint("left", left), _fingerprint("right", right))
    assert comparison.score is None
    assert comparison.shared_dimensions == shared


def test_cosine_handles_signed_values_and_extreme_finite_scales():
    left = _fingerprint("left", [1e308, -1e308])
    right = _fingerprint("right", [1e-320, -1e-320])
    assert cosine_similarity(left, right).score == 1
    reversed_direction = replace(right, values=tuple(-value for value in right.values))
    assert cosine_similarity(left, reversed_direction).score == -1


def test_pair_comparisons_require_compatible_and_well_formed_descriptors():
    left = _fingerprint("left", [1.0, None])
    right = _fingerprint("right", [1.0, 2.0])
    for invalid, message in (
        (replace(right, descriptor_version="other-profile"), "normalization profile"),
        (replace(right, raw=replace(right.raw, currency="USD")), "currency"),
        (replace(right, raw=replace(right.raw, descriptors=right.raw.descriptors[::-1])), "same ordered"),
        (replace(right, values=(1.0,)), "invalid descriptor layout"),
        (replace(right, values=(1.0, float("inf"))), "finite numbers"),
    ):
        with pytest.raises(ValueError, match=message):
            cosine_similarity(left, invalid)


def test_historical_ranking_keeps_coverage_ties_and_excludes_later_evidence():
    query = _fingerprint("query", [1.0, 1.0, 0.0], snapshot="target", as_of=QUERY_TIME)
    a = _fingerprint("alpha", [1.0, 1.0, 0.0], run_id="run-01")
    b = _fingerprint("bravo", [2.0, 2.0, 0.0])
    sparse = _fingerprint("sparse", [1.0, None, 0.0])
    orthogonal = _fingerprint("orthogonal", [1.0, -1.0, 0.0])
    late = _fingerprint("arrived-late", [1.0, 1.0, 0.0])
    cases = [
        sparse, b, orthogonal, a, query, late,
        _fingerprint("future", [1.0, 1.0, 0.0], as_of="2026-02-02T00:00:00Z"),
        _fingerprint("same-cutoff", [1.0, 1.0, 0.0], as_of=QUERY_TIME),
        _fingerprint("zero", [0.0, 0.0, 0.0]),
        replace(b, descriptor_version="different-profile"),
    ]
    availability = {
        (candidate.raw.ring_id, candidate.raw.snapshot_id, candidate.raw.run_id): HISTORY_TIME
        for candidate in (a, b, sparse, orthogonal)
    }
    availability[("arrived-late", "history", None)] = "2026-02-01T00:00:00.0000001Z"
    matches = rank_similar(query, cases, available_at=availability)
    assert [match.candidate.raw.ring_id for match in matches] == [
        "alpha", "bravo", "sparse", "orthogonal",
    ]
    assert [match.score for match in matches] == [1.0, 1.0, 1.0, 0.0]
    assert [match.shared_dimensions for match in matches] == [3, 3, 2, 3]
    assert rank_similar(query, reversed(cases), limit=2, available_at=availability) == matches[:2]
    assert rank_similar(query, [sparse], minimum_shared=3) == ()
    assert rank_similar(query, [a], limit=0) == ()
    assert {item.candidate.raw.ring_id for item in rank_similar(query, cases)} == {
        "alpha", "bravo", "sparse", "orthogonal", "arrived-late",
    }


def test_ranking_keeps_alternative_runs_separate_and_rejects_duplicate_records():
    query = _fingerprint("query", [1.0, 1.0], as_of=QUERY_TIME)
    checked = _fingerprint("historical", [1.0, 1.0], run_id="run-01")
    alternative = _fingerprint("historical", [1.0, 0.0], run_id="run-02")
    ranked = rank_similar(query, [alternative, checked])
    assert [item.candidate.raw.run_id for item in ranked] == ["run-01", "run-02"]
    with pytest.raises(ValueError, match="duplicate fingerprint candidate"):
        rank_similar(query, [checked, checked])
    with pytest.raises(ValueError, match="availability precedes its snapshot"):
        rank_similar(query, [checked], available_at={("historical", "history", "run-01"): "2026-01-24T00:00:00Z"})


def _decimal_reference(left, right):
    pairs = [
        (Decimal.from_float(a), Decimal.from_float(b))
        for a, b in zip(left, right, strict=True) if a is not None and b is not None
    ]
    with localcontext() as context:
        context.prec = 60
        dot = sum(a * b for a, b in pairs)
        magnitude = (sum(a * a for a, _ in pairs) * sum(b * b for _, b in pairs)).sqrt()
        return dot / magnitude


def test_exact_rank_matches_independent_high_precision_reference():
    random = Random(17)
    query = _fingerprint("query", [random.uniform(-3, 3) for _ in range(8)], as_of=QUERY_TIME)
    cases = [
        _fingerprint(f"candidate-{index:02d}", [
            random.uniform(-3, 3) if dim < 4 or random.random() > 0.25 else None for dim in range(8)
        ])
        for index in range(40)
    ]
    reference = sorted(
        ((_decimal_reference(query.values, item.values), item.raw.ring_id) for item in cases),
        reverse=True,
    )
    actual = rank_similar(query, reversed(cases), limit=10)
    assert [match.candidate.raw.ring_id for match in actual] == [ring for _, ring in reference[:10]]
    assert [match.score for match in actual] == pytest.approx([float(score) for score, _ in reference[:10]])


def test_renamed_network_scores_identically_with_real_genome_fingerprints():
    payload = json.loads(INPUT.read_bytes())
    raw = describe_fingerprint(run_spectra(payload), currency="INR", run_id="run-01")
    calibration_payload = json.loads(INPUT.with_name("spectra-aegis-inputs.json").read_bytes())
    calibration = describe_fingerprint(run_spectra(calibration_payload), currency="INR", run_id="run-03")
    scale = fit_normalizer(
        [ReferenceFingerprint(calibration, calibration.as_of)], fit_cutoff="2026-01-02T00:00:00Z"
    )
    names = {"A": "W", "B": "V", "C": "U"}
    for group in ("graph", "candidate_ring"):
        payload[group]["account_ids"] = [names[account] for account in reversed(payload[group]["account_ids"])]
    for transfer in payload["transactions"]:
        for field in ("source_account_id", "destination_account_id"):
            transfer[field] = names[transfer[field]]
    payload["transactions"].reverse()
    # Move the comparison snapshots after the independently fitted scale.
    reference = scale.transform(replace(raw, snapshot_id="reference", as_of=HISTORY_TIME))
    renamed = describe_fingerprint(run_spectra(payload), currency="INR", run_id="run-01")
    query = scale.transform(replace(renamed, ring_id="renamed-ring", snapshot_id="target", as_of=QUERY_TIME))
    match, = rank_similar(query, [reference])
    assert match.score == 1
    assert match.shared_dimensions == sum(value is not None for value in query.values)
    assert match.shared_dimensions < len(query.values)
