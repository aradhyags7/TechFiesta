from copy import deepcopy
from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest

from stratum_intelligence.chronos.lineage import CommunityRef, track_lineage
from stratum_intelligence.chronos.snapshots import daily_snapshot_records, prepare_snapshots


def _transaction(tx_id, source, target, *, day=1, dataset="lineage-lab"):
    return {
        "schema_version": "1.0.0",
        "dataset_id": dataset,
        "transaction_id": tx_id,
        "source_account_id": source,
        "destination_account_id": target,
        "timestamp": f"2026-01-0{day}T12:00:00Z",
        "amount_minor": 100,
        "currency": "INR",
    }


def _snapshots(transactions=(), *, days=2, window_days=7):
    records = daily_snapshot_records(date(2026, 1, 2), date(2026, 1, days + 1), prefix="lineage")
    return prepare_snapshots(transactions, records, window_days=window_days)


def _ring(snapshot, ring_id, accounts, score=0.7):
    return {
        "schema_version": "1.0.0",
        "snapshot_id": snapshot.snapshot_id,
        "ring_id": ring_id,
        "account_ids": list(accounts),
        "score": score,
    }


def test_renamed_community_retains_identity_and_original_scores():
    snapshots = _snapshots([_transaction("ab", "A", "B")])
    earlier, later = snapshots
    rings = [_ring(earlier, "old", "ABCD"), _ring(later, "new", "ABCDE", 0.8)]
    original = deepcopy(rings)
    initial, next_step = track_lineage(reversed(snapshots), reversed(rings))

    assert rings == original
    assert initial.communities[0].candidate_score == 0.7
    tracked, = next_step.communities
    assert tracked.candidate_score == 0.8
    assert tracked.ref == CommunityRef(later.snapshot_id, "new")
    assert tracked.identity == CommunityRef(earlier.snapshot_id, "old")
    continuation, = next_step.continuations
    assert continuation.shared_accounts == ("A", "B", "C", "D")
    assert continuation.jaccard == Fraction(4, 5)
    assert continuation.shared_transaction_ids == ("ab",)
    assert track_lineage(snapshots, rings) == (initial, next_step)


def test_internal_transactions_break_membership_tie_without_counting_later_activity():
    snapshots = _snapshots([
        _transaction("ab", "A", "B"),
        _transaction("outside", "A", "X"),
        _transaction("self", "C", "C"),
        _transaction("later-ac", "A", "C", day=2),
    ])
    earlier, later = snapshots
    rings = [
        _ring(earlier, "old", "ABC"), _ring(later, "a-unmatched", "AC"),
        _ring(later, "z-matched", "AB"),
    ]
    _, step = track_lineage(snapshots, rings)

    left, right = step.overlaps
    assert left.jaccard == right.jaccard == Fraction(2, 3)
    assert left.shared_transaction_ids == ()
    assert right.shared_transaction_ids == ("ab",)
    assert step.continuations == (right,)
    assert step.communities[1].identity == CommunityRef(earlier.snapshot_id, "old")


def test_unresolved_ties_ignore_candidate_ids_and_scores():
    earlier, later = _snapshots()
    rings = [
        _ring(earlier, "old", "ABC"), _ring(later, "old", "AB", 0.9),
        _ring(later, "new", "AC", 0.6),
    ]
    _, step = track_lineage([earlier, later], rings)

    assert len(step.overlaps) == 2
    assert step.continuations == ()
    assert all(community.identity == community.ref for community in step.communities)


def test_only_mutual_preference_carries_identity():
    earlier, later = _snapshots()
    rings = [
        _ring(earlier, "larger", "ABC"), _ring(earlier, "exact", "AB"),
        _ring(later, "next", "AB"),
    ]
    _, step = track_lineage([earlier, later], rings)

    assert len(step.overlaps) == 2
    assert step.continuations[0].previous.ring_id == "exact"
    assert len(step.continuations) == 1
    assert step.communities[0].identity == CommunityRef(earlier.snapshot_id, "exact")


def test_disjoint_reused_ids_and_weak_overlap_do_not_carry_identity():
    earlier, later = _snapshots()
    rings = [
        _ring(earlier, "reused", "AB"), _ring(earlier, "other", "WXY"),
        _ring(later, "reused", "CS"), _ring(later, "below-default", "WZ"),
        _ring(later, "empty", ""),
    ]
    _, default = track_lineage([earlier, later], rings)
    overlap, = default.overlaps
    assert overlap.jaccard == Fraction(1, 4)
    assert default.continuations == ()
    assert all(community.identity == community.ref for community in default.communities)
    _, lower = track_lineage([earlier, later], rings, minimum_jaccard=0.25)
    assert lower.continuations == (overlap,)


def test_adding_future_windows_leaves_prior_matches_unchanged():
    base = _transaction("ab", "A", "B")
    future = _transaction("ac", "A", "C", day=3)
    snapshots = _snapshots([base, future], days=3)
    earlier, later, newest = snapshots
    records = [
        _ring(earlier, "one", "AB"), _ring(later, "two", "AB"),
        _ring(newest, "three", "ABC"),
    ]
    expected = track_lineage(_snapshots([base]), records[:2])
    full = track_lineage(snapshots, records)

    assert full[:2] == expected
    assert full[-1].communities[0].identity == CommunityRef(earlier.snapshot_id, "one")
    assert full[-1].continuations[0].shared_transaction_ids == ("ab",)


def test_empty_snapshot_does_not_bridge_a_gap():
    earlier, empty, later = _snapshots(days=3)
    rings = [_ring(earlier, "one", "AB"), _ring(later, "two", "AB")]
    _, gap, end = track_lineage([earlier, empty, later], rings)
    assert gap.communities == end.continuations == ()
    assert end.communities[0].identity == CommunityRef(later.snapshot_id, "two")


def test_rejects_ambiguous_snapshot_references_and_invalid_thresholds():
    earlier, later = _snapshots()
    ring = _ring(earlier, "one", "AB")
    with pytest.raises(ValueError, match="unknown lineage snapshot"):
        track_lineage([later], [ring])
    with pytest.raises(ValueError, match="duplicate candidate ring"):
        track_lineage([earlier], [ring, ring])
    with pytest.raises(ValueError, match="duplicate snapshot ID"):
        track_lineage([earlier, earlier], [ring])
    with pytest.raises(ValueError, match="share the same cutoff"):
        track_lineage([earlier, replace(later, as_of=earlier.as_of)], [ring])
    for threshold in (0, 1.1, float("nan"), True):
        with pytest.raises(ValueError, match="minimum_jaccard"):
            track_lineage([earlier], [ring], minimum_jaccard=threshold)


def test_rejects_mixed_datasets_with_reused_identifiers():
    earlier, _ = _snapshots([_transaction("shared-id", "A", "B")])
    _, later = _snapshots([_transaction("shared-id", "A", "B", day=2, dataset="other")])
    rings = [_ring(earlier, "old", "AB"), _ring(later, "new", "AB")]
    with pytest.raises(ValueError, match="one dataset"):
        track_lineage([earlier, later], rings)
