"""Resolve ordered native AFCE paths against a frozen Spectra input."""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise

from .inputs import ObservedTransfer, Record, SpectraInputs, _timestamp_key
from .temporal import HoldingLink


@dataclass(frozen=True)
class NativeManifest:
    manifest: Record
    manifest_sha256: str


@dataclass(frozen=True)
class NativePath:
    transaction_ids: tuple[str, ...]
    amount_minor: int


@dataclass(frozen=True)
class NativeLead:
    hypothesis_id: str
    currency: str
    rank: int
    evidence_id: str
    paths: tuple[NativePath, ...]


@dataclass(frozen=True)
class NativeRunPaths:
    run_id: str
    manifest_sha256: str
    leads: tuple[NativeLead, ...]
    holding_links: tuple[HoldingLink, ...]


def _object(value: object, field: str) -> Record:
    if not isinstance(value, Mapping):
        raise ValueError(f"native AFCE {field} must be an object")
    return value


def _array(value: object, field: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"native AFCE {field} must be an array")
    return value


def _identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"native AFCE {field} must be a nonempty string")
    return value


def _amount(value: object, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"native AFCE {field} must be a positive integer")
    return value


def _lead(
    lead: Record, run_id: str, transfers: Mapping[str, ObservedTransfer],
) -> tuple[NativeLead, Counter[str], Counter[tuple[str, str]]]:
    support = _object(lead.get("support"), "lead support")
    currency = _identifier(support.get("currency"), "lead currency")
    rank = _amount(support.get("rank"), "lead rank")
    evidence = _object(lead.get("evidence"), "lead evidence")
    evidence_id = _identifier(evidence.get("evidence_id"), "lead evidence ID")
    if evidence.get("run_id") != run_id:
        raise ValueError("native AFCE lead evidence belongs to another run")

    paths = []
    usage: Counter[str] = Counter()
    transitions: Counter[tuple[str, str]] = Counter()
    for entry in _array(lead.get("paths"), "lead paths"):
        if not isinstance(entry, list) or len(entry) != 2:
            raise ValueError("native AFCE path must contain ordered transaction IDs and an amount")
        ids = tuple(_identifier(item, "path transaction ID") for item in _array(entry[0], "path transaction IDs"))
        amount = _amount(entry[1], "path amount")
        if len(ids) < 2 or len(set(ids)) != len(ids):
            raise ValueError("native AFCE path requires at least two distinct transfers without repeats")
        events = []
        for transaction_id in ids:
            transfer = transfers.get(transaction_id)
            if transfer is None or transfer.currency != currency:
                raise ValueError("native AFCE path transfer is outside the selected graph or currency")
            usage[transaction_id] += amount
            if usage[transaction_id] > transfer.amount_minor:
                raise ValueError("native AFCE lead exceeds observed transfer capacity")
            events.append(transfer)
        for incoming, outgoing in pairwise(events):
            if (
                incoming.destination_account_id != outgoing.source_account_id
                or _timestamp_key(incoming.timestamp) > _timestamp_key(outgoing.timestamp)
            ):
                raise ValueError("native AFCE path is not connected in its supplied direction")
            transitions[incoming.transaction_id, outgoing.transaction_id] += amount
        paths.append(NativePath(ids, amount))

    evidence_transactions = {
        _identifier(item, "lead evidence transaction ID")
        for item in _array(evidence.get("transaction_ids"), "lead evidence transaction IDs")
    }
    if not paths or evidence_transactions != usage.keys():
        raise ValueError("native AFCE lead evidence does not match its path transactions")
    reported = {}
    for entry in _array(support.get("transitions"), "lead transitions"):
        row = _object(entry, "transition")
        pair = _identifier(row.get("from"), "transition source"), _identifier(row.get("to"), "transition target")
        if pair in reported:
            raise ValueError("duplicate native AFCE transition within one lead")
        reported[pair] = _amount(row.get("amount_minor"), "transition amount")
    if reported != dict(transitions):
        raise ValueError("native AFCE transitions do not match the ordered paths")
    return NativeLead(
        _identifier(lead.get("hypothesis_id"), "hypothesis ID"), currency, rank, evidence_id, tuple(paths),
    ), usage, transitions


def resolve_native_paths(inputs: SpectraInputs, source: NativeManifest) -> NativeRunPaths:
    """Retain every lead and derive holding links only from published winners."""
    if not isinstance(source.manifest_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", source.manifest_sha256):
        raise ValueError("native AFCE manifest digest must be 64 lowercase hexadecimal characters")
    manifest = _object(source.manifest, "manifest")
    context = _object(manifest.get("context"), "manifest context")
    if context.get("adapter_version") != 4:
        raise ValueError("unsupported native AFCE manifest version")
    run_id = _identifier(context.get("run_id"), "run ID")
    run = next((item for item in inputs.hypotheses if item.run_id == run_id), None)
    cutoff = context.get("as_of")
    if (
        run is None or context.get("snapshot_id") != inputs.snapshot_id
        or context.get("graph_id") != inputs.graph_id or context.get("ring_id") != inputs.ring_id
        or not isinstance(cutoff, str) or not cutoff.endswith("Z")
        or _timestamp_key(cutoff) != _timestamp_key(inputs.as_of)
    ):
        raise ValueError("native AFCE manifest does not match the selected run and snapshot")
    dataset = _identifier(context.get("dataset_id"), "dataset ID")
    if any(row.dataset_id != dataset for row in inputs.observed_transfers):
        raise ValueError("native AFCE manifest belongs to another dataset")

    transfers = {row.transaction_id: row for row in inputs.observed_transfers}
    published = {row.transaction.transaction_id: row for row in run.allocations}
    if len(published) != len(run.allocations):
        raise ValueError("native AFCE result must have one published allocation per transfer")
    leads = []
    links = []
    seen_ranks = set()
    winning_ids = set()
    winning_transactions = set()
    for value in _array(manifest.get("leads"), "manifest leads"):
        lead, usage, transitions = _lead(_object(value, "lead"), run_id, transfers)
        key = lead.currency, lead.rank
        if key in seen_ranks:
            raise ValueError("duplicate native AFCE lead rank for one currency")
        seen_ranks.add(key)
        leads.append(lead)
        if lead.rank == 1:
            if lead.evidence_id not in run.evidence_ids or any(
                transaction_id not in published or published[transaction_id].amount_minor != amount
                for transaction_id, amount in usage.items()
            ):
                raise ValueError("native AFCE winner does not match the published evidence and allocations")
            winning_ids.add(lead.evidence_id)
            winning_transactions.update(usage)
            links.extend(
                HoldingLink(run_id, published[incoming].allocation_id, published[outgoing].allocation_id, amount)
                for (incoming, outgoing), amount in transitions.items()
                if transfers[incoming].source_account_id != transfers[incoming].destination_account_id
                and transfers[outgoing].source_account_id != transfers[outgoing].destination_account_id
            )
    if winning_ids != set(run.evidence_ids) or winning_transactions != published.keys():
        raise ValueError("native AFCE manifest is missing published winners")
    return NativeRunPaths(run_id, source.manifest_sha256, tuple(leads), tuple(links))
