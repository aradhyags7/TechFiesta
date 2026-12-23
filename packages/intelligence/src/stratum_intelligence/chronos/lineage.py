"""Track candidate network continuity through adjacent historical snapshots."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from typing import Literal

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
class LineageEvent:
    """A membership change inferred from adjacent candidate lists."""

    kind: Literal["continuation", "expansion", "disappearance", "split", "merge", "migration"]
    previous: tuple[CommunityRef, ...]
    current: tuple[CommunityRef, ...]
    account_ids: tuple[str, ...]
    overlaps: tuple[CommunityOverlap, ...]


@dataclass(frozen=True)
class LineageStep:
    snapshot: HistoricalSnapshot
    communities: tuple[TrackedCommunity, ...]
    overlaps: tuple[CommunityOverlap, ...]
    continuations: tuple[CommunityOverlap, ...]
    events: tuple[LineageEvent, ...] = ()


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


def _membership_counts(communities: Iterable[TrackedCommunity]) -> Counter[str]:
    return Counter(account for community in communities for account in community.account_ids)


def _branch_events(
    kind: Literal["split", "merge"],
    groups: dict[CommunityRef, list[CommunityOverlap]],
    anchors: dict[CommunityRef, TrackedCommunity],
    exclusive: dict[CommunityOverlap, tuple[str, ...]],
) -> Iterable[LineageEvent]:
    for anchor, links in groups.items():
        if len(links) < 2:
            continue
        accounts = {account for link in links for account in exclusive[link]}
        if len(accounts) * 2 > len(anchors[anchor].account_ids):
            yield LineageEvent(
                kind=kind,
                previous=tuple(dict.fromkeys(link.previous for link in links)),
                current=tuple(dict.fromkeys(link.current for link in links)),
                account_ids=tuple(sorted(accounts)),
                overlaps=tuple(links),
            )


def _events(
    previous: LineageStep,
    communities: tuple[TrackedCommunity, ...],
    overlaps: tuple[CommunityOverlap, ...],
    continuations: tuple[CommunityOverlap, ...],
) -> tuple[LineageEvent, ...]:
    before = {community.ref: community for community in previous.communities}
    after = {community.ref: community for community in communities}
    successors = {link.previous: link.current for link in continuations}
    predecessors = {link.current: link.previous for link in continuations}
    previous_memberships = _membership_counts(before.values())
    current_memberships = _membership_counts(after.values())
    events: list[LineageEvent] = []
    for link in continuations:
        source, target = before[link.previous].account_ids, after[link.current].account_ids
        events.append(LineageEvent(
            "continuation", (link.previous,), (link.current,), link.shared_accounts, (link,)
        ))
        if len(target) > len(source):
            events.append(LineageEvent(
                "expansion", (link.previous,), (link.current,), tuple(sorted(target - source)),
                (link,),
            ))

    split_groups: dict[CommunityRef, list[CommunityOverlap]] = defaultdict(list)
    merge_groups: dict[CommunityRef, list[CommunityOverlap]] = defaultdict(list)
    exclusive: dict[CommunityOverlap, tuple[str, ...]] = {}
    for link in overlaps:
        accounts = tuple(
            account for account in link.shared_accounts
            if previous_memberships[account] == current_memberships[account] == 1
        )
        if not accounts:
            continue
        exclusive[link] = accounts
        source, target = link.previous, link.current
        successor, predecessor = successors.get(source), predecessors.get(target)

        # A branch accounts for most of its own membership and has no competing
        # continuation. Combined branch evidence must also cover most of the anchor.
        target_majority = len(accounts) * 2 > len(after[target].account_ids)
        source_majority = len(accounts) * 2 > len(before[source].account_ids)
        if target_majority and (predecessor is None or predecessor == source):
            split_groups[source].append(link)
        if source_majority and (successor is None or successor == target):
            merge_groups[target].append(link)

        # A move between continuing identities is distinct from a branch.
        if successor is not None and successor != target and predecessor is not None:
            events.append(LineageEvent("migration", (source,), (target,), accounts, (link,)))

    events.extend(_branch_events("split", split_groups, before, exclusive))
    events.extend(_branch_events("merge", merge_groups, after, exclusive))
    represented = {link.previous for link in overlaps}
    for ref, community in before.items():
        if community.account_ids and ref not in represented:
            events.append(LineageEvent(
                "disappearance", (ref,), (), tuple(sorted(community.account_ids)), ()
            ))
    return tuple(events)


def track_lineage(
    snapshots: Iterable[HistoricalSnapshot],
    candidate_rings: Iterable[Record],
    *,
    minimum_jaccard: float = 0.5,
) -> tuple[LineageStep, ...]:
    """Carry stable identities and report events between adjacent windows."""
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
        tracked = tuple(communities)
        events = _events(steps[-1], tracked, overlaps, continuations) if steps else ()
        steps.append(LineageStep(snapshot, tracked, overlaps, continuations, events))
        previous_evidence = evidence
    return tuple(steps)
