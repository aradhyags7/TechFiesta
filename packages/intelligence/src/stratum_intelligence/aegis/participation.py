"""Summarize interactions and supported onward transfers for Aegis review."""

from collections import defaultdict
from dataclasses import dataclass
from operator import attrgetter

from ..spectra.inputs import ObservedTransfer, _timestamp_key
from ..spectra.pipeline import SpectraResult
from ..spectra.role_rules import MAX_HOLD_SECONDS
from ..spectra.temporal import HoldingLink, _seconds
from .exposure import Exposure, compute_exposure


@dataclass(frozen=True)
class Interaction:
    counterparty_id: str
    transaction_ids: tuple[str, ...]
    attributed_transaction_ids: tuple[str, ...]


@dataclass(frozen=True)
class Participation:
    exposure: Exposure
    interactions: tuple[Interaction, ...]
    subsequent_payment_ids: tuple[str, ...]
    forwarding_links: tuple[HoldingLink, ...]
    rapid_forwarded_minor: int | None

    @property
    def repeated_counterparty_count(self) -> int:
        return sum(len(item.transaction_ids) >= 2 for item in self.interactions)

    @property
    def repeated_attributed_counterparty_count(self) -> int:
        return sum(len(item.attributed_transaction_ids) >= 2 for item in self.interactions)

    @property
    def forwarded_minor(self) -> int | None:
        if not self.forwarding_links:
            return None
        return sum(link.amount_minor for link in self.forwarding_links)

    @property
    def forwarding_ratio(self) -> float | None:
        forwarded = self.forwarded_minor
        if forwarded is None or not self.exposure.exposure_minor:
            return None
        return forwarded / self.exposure.exposure_minor


def _interactions(
    account_id: str, transfers: list[ObservedTransfer], attributed_ids: set[str]
) -> tuple[tuple[Interaction, ...], tuple[str, ...]]:
    """Count payments in either direction and retain strictly later outflows."""
    by_counterparty: dict[str, list[str]] = defaultdict(list)
    subsequent = []
    first_receipt = None
    for transfer in transfers:
        if transfer.destination_account_id == account_id:
            counterparty = transfer.source_account_id
            if first_receipt is None and transfer.transaction_id in attributed_ids:
                first_receipt = _timestamp_key(transfer.timestamp)
        else:
            counterparty = transfer.destination_account_id
            if first_receipt is not None and _timestamp_key(transfer.timestamp) > first_receipt:
                subsequent.append(transfer.transaction_id)
        by_counterparty[counterparty].append(transfer.transaction_id)

    interactions = tuple(
        Interaction(
            counterparty_id=counterparty,
            transaction_ids=tuple(ids),
            attributed_transaction_ids=tuple(tx_id for tx_id in ids if tx_id in attributed_ids),
        )
        for counterparty, ids in sorted(by_counterparty.items())
    )
    return interactions, tuple(subsequent)


def compute_participation(spectra: SpectraResult) -> tuple[Participation, ...]:
    """Use the snapshot and validated allocation matches returned by run_spectra."""
    members = set(spectra.inputs.ring_account_ids)
    activity: dict[tuple[str, str], list[ObservedTransfer]] = defaultdict(list)
    for transfer in spectra.inputs.observed_transfers:
        if transfer.source_account_id == transfer.destination_account_id:
            continue
        for account_id in (transfer.source_account_id, transfer.destination_account_id):
            if account_id in members:
                activity[account_id, transfer.currency].append(transfer)

    attributed_ids: dict[str, set[str]] = defaultdict(set)
    transfers = {}
    for run in spectra.inputs.hypotheses:
        for allocation in run.allocations:
            if allocation.amount_minor > 0:
                attributed_ids[run.run_id].add(allocation.transaction.transaction_id)
                if spectra.holding_links:
                    transfers[run.run_id, allocation.allocation_id] = allocation.transaction

    links: dict[tuple[str, str, str], list[HoldingLink]] = defaultdict(list)
    rapid_amounts: dict[tuple[str, str, str], int] = defaultdict(int)
    link_order = attrgetter("incoming_allocation_id", "outgoing_allocation_id", "amount_minor")
    for link in sorted(spectra.holding_links, key=link_order):
        received = transfers[link.run_id, link.incoming_allocation_id]
        sent = transfers[link.run_id, link.outgoing_allocation_id]
        key = (link.run_id, received.destination_account_id, received.currency)
        links[key].append(link)
        if _seconds(sent.timestamp) - _seconds(received.timestamp) <= MAX_HOLD_SECONDS:
            rapid_amounts[key] += link.amount_minor

    rows = []
    for exposure in compute_exposure(spectra):
        key = (exposure.run_id, exposure.account_id, exposure.currency)
        interactions, subsequent = _interactions(
            exposure.account_id,
            activity[exposure.account_id, exposure.currency],
            attributed_ids[exposure.run_id],
        )
        rows.append(
            Participation(
                exposure=exposure,
                interactions=interactions,
                subsequent_payment_ids=subsequent,
                forwarding_links=tuple(links.get(key, ())),
                rapid_forwarded_minor=rapid_amounts[key] if key in links else None,
            )
        )
    return tuple(rows)
