"""Track candidate network continuity through adjacent historical snapshots."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite

from ..spectra.inputs import ObservedTransfer, Record, _timestamp_key
from ..spectra.pipeline import _validator
from .snapshots import HistoricalSnapshot


@dataclass(frozen=True)
class CommunityRef:
    snapshot_id: str
    ring_id: str


@dataclass(frozen=True)
class TrackedCommunity:
    ref: CommunityRef
    identity: CommunityRef
    account_ids: frozenset[str]
    candidate_score: float


@dataclass(frozen=True)
class CommunityOverlap:
    previous: CommunityRef
    current: CommunityRef
    shared_accounts: tuple[str, ...]
    membership_union_size: int
    shared_transaction_ids: tuple[str, ...]

    @property
    def jaccard(self) -> Fraction:
        return Fraction(len(self.shared_accounts), self.membership_union_size)


@dataclass(frozen=True)
class LineageStep:
    snapshot: HistoricalSnapshot
    communities: tuple[TrackedCommunity, ...]
    overlaps: tuple[CommunityOverlap, ...]
    continuations: tuple[CommunityOverlap, ...]


def _internal_evidence(
    snapshot: HistoricalSnapshot, members: dict[str, frozenset[str]]
) -> dict[str, frozenset[ObservedTransfer]]:
    rings_by_account: dict[str, set[str]] = defaultdict(set)
    for ring_id, account_ids in members.items():
        for account_id in account_ids:
            rings_by_account[account_id].add(ring_id)
    evidence: dict[str, set[ObservedTransfer]] = defaultdict(set)
    for transfer in snapshot.observed_transfers:
        source, target = transfer.source_account_id, transfer.destination_account_id
        if source != target and source in rings_by_account and target in rings_by_account:
            for ring_id in rings_by_account[source] & rings_by_account[target]:
                evidence[ring_id].add(transfer)
    return {ring_id: frozenset(transfers) for ring_id, transfers in evidence.items()}


def _overlaps(
    previous: LineageStep,
    snapshot: HistoricalSnapshot,
    members: dict[str, frozenset[str]],
    old_evidence: dict[str, frozenset[ObservedTransfer]],
    new_evidence: dict[str, frozenset[ObservedTransfer]],
) -> tuple[CommunityOverlap, ...]:
    empty = frozenset()
    overlaps = []
    for old in previous.communities:
        for ring_id, account_ids in members.items():
            shared = old.account_ids & account_ids
            if shared:
                transfers = (
                    old_evidence.get(old.ref.ring_id, empty) & new_evidence.get(ring_id, empty)
                )
                overlaps.append(CommunityOverlap(
                    previous=old.ref,
                    current=CommunityRef(snapshot.snapshot_id, ring_id),
                    shared_accounts=tuple(sorted(shared)),
                    membership_union_size=len(old.account_ids | account_ids),
                    shared_transaction_ids=tuple(sorted(tx.transaction_id for tx in transfers)),
                ))
    return tuple(overlaps)


def _rank(overlap: CommunityOverlap) -> tuple[Fraction, int]:
    return overlap.jaccard, len(overlap.shared_transaction_ids)


def _unique_best(groups: dict[CommunityRef, list[CommunityOverlap]]) -> set[CommunityOverlap]:
    winners = set()
    for options in groups.values():
        top_rank = max(map(_rank, options))
        tied = [option for option in options if _rank(option) == top_rank]
        if len(tied) == 1:
            winners.add(tied[0])
    return winners


def _continuations(
    overlaps: tuple[CommunityOverlap, ...], threshold: Fraction
) -> tuple[CommunityOverlap, ...]:
    by_previous: dict[CommunityRef, list[CommunityOverlap]] = defaultdict(list)
    by_current: dict[CommunityRef, list[CommunityOverlap]] = defaultdict(list)
    for overlap in overlaps:
        if overlap.jaccard >= threshold:
            by_previous[overlap.previous].append(overlap)
            by_current[overlap.current].append(overlap)
    mutual = _unique_best(by_previous) & _unique_best(by_current)
    return tuple(overlap for overlap in overlaps if overlap in mutual)


def track_lineage(
    snapshots: Iterable[HistoricalSnapshot],
    candidate_rings: Iterable[Record],
    *,
    minimum_jaccard: float = 0.5,
) -> tuple[LineageStep, ...]:
    """Carry stable identities through mutually preferred adjacent matches."""
    if isinstance(minimum_jaccard, bool) or not 0 < minimum_jaccard <= 1:
        raise ValueError("minimum_jaccard must be greater than zero and at most one")
    threshold = Fraction(str(minimum_jaccard))
    ordered = sorted(snapshots, key=lambda snapshot: _timestamp_key(snapshot.as_of))
    by_snapshot: dict[str, dict[str, Record]] = {snapshot.snapshot_id: {} for snapshot in ordered}
    if len(by_snapshot) != len(ordered):
        raise ValueError("duplicate snapshot ID in lineage series")
    if len({_timestamp_key(snapshot.as_of) for snapshot in ordered}) != len(ordered):
        raise ValueError("multiple lineage snapshots share the same cutoff")
    if len({tx.dataset_id for snapshot in ordered for tx in snapshot.observed_transfers}) > 1:
        raise ValueError("lineage snapshots must come from one dataset")

    validate_ring = _validator("ml/candidate-ring").validate
    for ring in candidate_rings:
        validate_ring(ring)
        if not isfinite(ring["score"]):
            raise ValueError("candidate score must be finite")
        snapshot_id, ring_id = ring["snapshot_id"], ring["ring_id"]
        if snapshot_id not in by_snapshot:
            raise ValueError(f"unknown lineage snapshot for candidate ring: {snapshot_id}")
        if ring_id in by_snapshot[snapshot_id]:
            raise ValueError(f"duplicate candidate ring {ring_id} in snapshot {snapshot_id}")
        by_snapshot[snapshot_id][ring_id] = ring

    steps: list[LineageStep] = []
    previous_evidence: dict[str, frozenset[ObservedTransfer]] = {}
    for snapshot in ordered:
        rings = by_snapshot[snapshot.snapshot_id]
        members = {ring_id: frozenset(rings[ring_id]["account_ids"]) for ring_id in sorted(rings)}
        evidence = _internal_evidence(snapshot, members)
        overlaps = ()
        prior_identities = {}
        if steps:
            overlaps = _overlaps(steps[-1], snapshot, members, previous_evidence, evidence)
            prior_identities = {
                community.ref: community.identity for community in steps[-1].communities
            }
        continuations = _continuations(overlaps, threshold)
        inherited = {link.current: prior_identities[link.previous] for link in continuations}
        communities = []
        for ring_id, account_ids in members.items():
            ref = CommunityRef(snapshot.snapshot_id, ring_id)
            communities.append(TrackedCommunity(
                ref=ref,
                identity=inherited.get(ref, ref),
                account_ids=account_ids,
                candidate_score=rings[ring_id]["score"],
            ))
        steps.append(LineageStep(snapshot, tuple(communities), overlaps, continuations))
        previous_evidence = evidence
    return tuple(steps)
