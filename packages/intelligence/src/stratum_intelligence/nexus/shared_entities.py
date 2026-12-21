"""Find shared membership, verified identifiers and transaction references."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations

from ..spectra.inputs import ObservedTransfer, Record, _timestamp_key
from ..spectra.pipeline import _validator
from .network_links import ObservedNetwork, _rings_by_account


IDENTIFIER_KINDS = frozenset({"device", "contact", "payment_endpoint"})
RingPair = tuple[str, str]


@dataclass(frozen=True)
class IdentifierAssociation:
    """An upstream association using an opaque identifier and its evidence reference."""

    account_id: str
    kind: str
    namespace: str
    identifier_id: str
    evidence_id: str
    observed_at: str
    verified_at: str | None = None


@dataclass(frozen=True)
class SharedIdentifier:
    kind: str
    namespace: str
    identifier_id: str
    source_associations: tuple[IdentifierAssociation, ...]
    target_associations: tuple[IdentifierAssociation, ...]


@dataclass(frozen=True)
class EvidenceReference:
    evidence_id: str
    run_id: str
    observed_at: str


@dataclass(frozen=True)
class SharedTransaction:
    transfer: ObservedTransfer
    source_evidence: tuple[EvidenceReference, ...]
    target_evidence: tuple[EvidenceReference, ...]


@dataclass(frozen=True)
class SharedNetworkLink:
    snapshot_id: str
    graph_id: str
    as_of: str
    source_ring_id: str
    target_ring_id: str
    shared_account_ids: tuple[str, ...]
    identifiers: tuple[SharedIdentifier, ...]
    transactions: tuple[SharedTransaction, ...]


def _utc_key(timestamp: str) -> tuple[datetime, str]:
    _validator("common/timestamp").validate({"schema_version": "1.0.0", "value": timestamp})
    return _timestamp_key(timestamp)


def _association_order(association: IdentifierAssociation) -> tuple[str, ...]:
    return (
        association.account_id, association.evidence_id, association.observed_at,
        association.verified_at or "",
    )


def _shared_identifiers(
    network: ObservedNetwork, owners: dict[str, list[str]],
    associations: Iterable[IdentifierAssociation],
) -> dict[RingPair, list[SharedIdentifier]]:
    by_identifier: dict[tuple[str, str, str], dict[str, set[IdentifierAssociation]]] = defaultdict(
        lambda: defaultdict(set)
    )
    cutoff = _timestamp_key(network.as_of)
    for association in associations:
        if association.kind not in IDENTIFIER_KINDS or association.verified_at is None:
            continue
        memberships = owners.get(association.account_id)
        if not memberships:
            continue
        if not all(isinstance(field, str) and field for field in (
            association.namespace, association.identifier_id, association.evidence_id,
        )):
            raise ValueError("verified associations need a namespace, opaque identifier and evidence ID")
        seen_at = _utc_key(association.observed_at)
        verified_at = _utc_key(association.verified_at)
        if verified_at < seen_at:
            raise ValueError("identifier verification precedes its observation")
        if verified_at > cutoff:
            continue
        key = association.kind, association.namespace, association.identifier_id
        for ring_id in memberships:
            by_identifier[key][ring_id].add(association)

    by_pair: dict[RingPair, list[SharedIdentifier]] = defaultdict(list)
    for (kind, namespace, identifier_id), rings in sorted(by_identifier.items()):
        for left, right in combinations(sorted(rings), 2):
            left_accounts = {item.account_id for item in rings[left]}
            right_accounts = {item.account_id for item in rings[right]}
            # A shared membership alone cannot corroborate a second identifier link.
            source = [
                item for item in rings[left]
                if len(right_accounts) > 1 or item.account_id not in right_accounts
            ]
            target = [
                item for item in rings[right]
                if len(left_accounts) > 1 or item.account_id not in left_accounts
            ]
            if source and target:
                by_pair[left, right].append(SharedIdentifier(
                    kind, namespace, identifier_id,
                    tuple(sorted(source, key=_association_order)),
                    tuple(sorted(target, key=_association_order)),
                ))
    return by_pair


def _request_rings(
    network: ObservedNetwork, requests: Iterable[Record], transactions: dict[str, ObservedTransfer]
) -> dict[str, str]:
    validate = _validator("engine/afce-request").validate
    ring_ids = {ring.ring_id for ring in network.rings}
    by_run = {}
    for request in requests:
        validate(request)
        run_id, ring_id = request["run_id"], request["ring_id"]
        if request["snapshot_id"] != network.snapshot_id or ring_id not in ring_ids:
            raise ValueError(f"AFCE request {run_id} does not belong to a ring in this snapshot")
        if run_id in by_run:
            raise ValueError(f"duplicate AFCE request run ID: {run_id}")
        if set(request["seed_transaction_ids"]) - transactions.keys():
            raise ValueError(f"AFCE request {run_id} references a seed outside the selected graph")
        by_run[run_id] = ring_id
    return by_run


def _shared_transactions(
    network: ObservedNetwork, requests: Iterable[Record], evidence: Iterable[Record]
) -> dict[RingPair, list[SharedTransaction]]:
    transactions = {row.transaction_id: row for row in network.observed_transfers}
    by_run = _request_rings(network, requests, transactions)
    cutoff = _timestamp_key(network.as_of)
    validate = _validator("investigation/evidence").validate
    seen = set()
    by_transaction: dict[str, dict[str, list[EvidenceReference]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for record in evidence:
        validate(record)
        observed_at = _timestamp_key(record["observed_at"])
        if observed_at > cutoff:
            continue
        evidence_id, run_id = record["evidence_id"], record["run_id"]
        if evidence_id in seen:
            raise ValueError(f"duplicate evidence ID: {evidence_id}")
        seen.add(evidence_id)
        if run_id not in by_run:
            raise ValueError(f"unknown AFCE run for evidence {evidence_id}: {run_id}")
        for transaction_id in record["transaction_ids"]:
            transfer = transactions.get(transaction_id)
            if transfer is None:
                raise ValueError(f"evidence {evidence_id} references a transaction outside the selected graph")
            if _timestamp_key(transfer.timestamp) > observed_at:
                raise ValueError(f"evidence {evidence_id} predates transaction {transaction_id}")
            by_transaction[transaction_id][by_run[run_id]].append(
                EvidenceReference(evidence_id, run_id, record["observed_at"])
            )

    by_pair: dict[RingPair, list[SharedTransaction]] = defaultdict(list)
    for transfer in network.observed_transfers:
        rings = by_transaction.get(transfer.transaction_id, {})
        for left, right in combinations(sorted(rings), 2):
            by_pair[left, right].append(SharedTransaction(
                transfer,
                tuple(sorted(rings[left], key=lambda row: row.evidence_id)),
                tuple(sorted(rings[right], key=lambda row: row.evidence_id)),
            ))
    return by_pair


def build_shared_links(
    network: ObservedNetwork, *,
    identifier_associations: Iterable[IdentifierAssociation] = (),
    requests: Iterable[Record] = (),
    evidence: Iterable[Record] = (),
) -> tuple[SharedNetworkLink, ...]:
    """Group shared evidence by unordered ring pair within the same snapshot."""
    owners = _rings_by_account(network.rings)
    memberships: dict[RingPair, list[str]] = defaultdict(list)
    for account, rings in sorted(owners.items()):
        for pair in combinations(rings, 2):
            memberships[pair].append(account)
    identifiers = _shared_identifiers(network, owners, identifier_associations)
    transactions = _shared_transactions(network, requests, evidence)
    return tuple(
        SharedNetworkLink(
            snapshot_id=network.snapshot_id, graph_id=network.graph_id, as_of=network.as_of,
            source_ring_id=left, target_ring_id=right,
            shared_account_ids=tuple(memberships.get((left, right), ())),
            identifiers=tuple(identifiers.get((left, right), ())),
            transactions=tuple(transactions.get((left, right), ())),
        )
        for left, right in sorted(memberships.keys() | identifiers.keys() | transactions.keys())
    )
