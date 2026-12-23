import json
from dataclasses import replace
from pathlib import Path

import pytest

from stratum_intelligence.genome.normalization import FingerprintVector
from stratum_intelligence.genome.pipeline import fingerprint_record, load_fingerprint, replay_fixture
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads


FIXTURE = Path(__file__).with_name("fixtures") / "genome-handoff-inputs.json"
QUERY_CUTOFF = "2026-01-07T10:00:00Z"
EARLIER = "2026-01-06T10:00:00Z"


def _vector(ring_id, values, *, run_id=None, snapshot_id="snap-history", as_of=EARLIER):
    return FingerprintVector(
        ring_id, snapshot_id, as_of, "INR", run_id, "test-layout", "test-profile",
        ("density", "span", "repeated_pair_share"), tuple(values),
    )


def _query(values=(1.0, 1.0, None)):
    return _vector("query", values, snapshot_id="snap-query", as_of=QUERY_CUTOFF)


def _key(vector):
    return vector.ring_id, vector.snapshot_id, vector.run_id


def _available(*vectors):
    return {_key(vector): vector.as_of for vector in vectors}


def test_genome_handoff_builds_review_leads_from_v1_records_and_keeps_scores():
    handoff = replay_fixture(json.loads(FIXTURE.read_bytes()))

    def reload(fingerprint):
        return load_fingerprint(
            fingerprint_record(fingerprint, profile=handoff.profile),
            profile=handoff.profile, as_of=fingerprint.raw.as_of, run_id=fingerprint.raw.run_id,
        )

    query = reload(handoff.query)
    candidates = tuple(reload(row) for row in handoff.candidates)
    leads = build_similarity_leads(query, candidates, available_at=handoff.available_at, minimum_shared=20)
    assert leads == build_similarity_leads(
        handoff.query, reversed(handoff.candidates), available_at=handoff.available_at, minimum_shared=20
    )
    assert [lead.target_ring_id for lead in leads] == ["earlier-chain", "earlier-fan"]
    assert [lead.score for lead in leads] == [row.score for row in handoff.matches]
    assert [lead.shared_dimensions for lead in leads] == [51, 46]
    exact = leads[0]
    assert exact.kind == "similarity"
    assert exact.review_required is True
    assert exact.source_ring_id == "query-chain"
    assert exact.source.snapshot_id == "snap-query-chain"
    assert exact.target.run_id == "run-earlier-chain"
    assert exact.descriptor_version == handoff.profile.descriptor_version
    assert exact.currency == "INR"
    assert exact.shared_fraction == pytest.approx(51 / 55)
    assert "burstiness" not in exact.shared_descriptors


def test_shared_names_and_coverage_count_measured_zero_and_exclude_missing():
    query = _query((0.0, 1.0, None))
    older = _vector("older", (1.0, 0.0, 1.0))
    lead, = build_similarity_leads(
        query, [older], available_at=_available(query, older), minimum_score=0.0,
    )
    assert lead.score == 0
    assert lead.shared_descriptors == ("density", "span")
    assert lead.total_dimensions == 3
    assert lead.shared_fraction == pytest.approx(2 / 3)


def test_no_leads_for_same_ring_later_or_unavailable_cases():
    query = _query()
    good = _vector("good", query.values)
    same_ring = replace(good, ring_id=query.ring_id)
    later = replace(good, ring_id="later", as_of="2026-01-08T00:00:00Z")
    same_cutoff = replace(good, ring_id="same-cutoff", as_of=QUERY_CUTOFF)
    late_evidence = replace(good, ring_id="late-evidence")
    unknown_evidence = replace(good, ring_id="unknown-evidence")
    incompatible = replace(good, ring_id="incompatible", descriptor_version="other-profile")
    availability = _available(query, good, same_ring, later, same_cutoff, incompatible)
    availability[_key(good)] = QUERY_CUTOFF
    availability[_key(late_evidence)] = "2026-01-07T10:00:00.0000001Z"
    lead, = build_similarity_leads(
        query, [same_ring, later, same_cutoff, late_evidence, unknown_evidence, incompatible, good],
        available_at=availability,
    )
    assert lead.target_ring_id == "good"
    assert lead.target.available_at == QUERY_CUTOFF


def test_limits_apply_to_cross_ring_results_and_preserve_alternative_runs():
    query = _query()
    earlier_query = _vector("query", (1.0, 1.0, None))
    a = _vector("candidate", (1.0, 1.0, None), run_id="run-a")
    b = replace(a, run_id="run-b")
    sparse = _vector("sparse", (1.0, None, None))
    low = _vector("opposite", (-1.0, -1.0, None))
    candidates = [b, earlier_query, sparse, low, a]
    availability = _available(query, *candidates)
    leads = build_similarity_leads(
        query, candidates, available_at=availability, minimum_shared=2, minimum_score=0.9,
    )
    assert [lead.target.run_id for lead in leads] == ["run-a", "run-b"]
    assert build_similarity_leads(
        query, reversed(candidates), available_at=availability, minimum_shared=2,
        minimum_score=0.9, limit=1,
    ) == leads[:1]


def test_preserves_late_query_availability_without_moving_historical_cutoff():
    query = _query()
    available = _vector("available", query.values)
    late = _vector("late", query.values)
    readiness = _available(query, available, late)
    readiness[_key(query)] = "2026-01-07T10:05:00Z"
    readiness[_key(late)] = "2026-01-07T10:01:00Z"
    lead, = build_similarity_leads(query, [late, available], available_at=readiness)
    assert lead.source.as_of == QUERY_CUTOFF
    assert lead.source.available_at == readiness[_key(query)]
    assert lead.target_ring_id == "available"


def test_missing_or_inconsistent_availability_is_rejected():
    query = _query()
    older = _vector("older", query.values)
    with pytest.raises(ValueError, match="query fingerprint has no recorded"):
        build_similarity_leads(query, [older], available_at=_available(older))
    with pytest.raises(ValueError, match="query fingerprint availability precedes"):
        build_similarity_leads(query, [older], available_at={_key(query): EARLIER})
    with pytest.raises(ValueError, match="fingerprint availability precedes its snapshot"):
        build_similarity_leads(
            query, [older], available_at=_available(query) | {_key(older): "2026-01-05T00:00:00Z"},
        )


@pytest.mark.parametrize("threshold", [True, 1.01, -1.01, float("nan")])
def test_rejects_invalid_similarity_thresholds(threshold):
    query = _query()
    with pytest.raises(ValueError, match="minimum_score"):
        build_similarity_leads(query, [], available_at=_available(query), minimum_score=threshold)
