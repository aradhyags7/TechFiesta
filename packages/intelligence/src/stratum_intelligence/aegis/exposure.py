"""Measure incoming financial exposure for each Spectra reconstruction."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from ..spectra.pipeline import SpectraResult


@dataclass(frozen=True)
class Exposure:
    snapshot_id: str
    ring_id: str
    account_id: str
    run_id: str
    currency: str
    observed_incoming_minor: int
    exposure_minor: int
    incoming_transaction_ids: tuple[str, ...]
    allocation_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    budget_exhausted: bool

    @property
    def exposure_ratio(self) -> float | None:
        """Share of observed incoming value attributed within this run."""
        if not self.observed_incoming_minor:
            return None
        return self.exposure_minor / self.observed_incoming_minor


def compute_exposure(spectra: SpectraResult) -> tuple[Exposure, ...]:
    """Use the validated snapshot, including payers outside the candidate ring."""
    inputs = spectra.inputs
    members = set(inputs.ring_account_ids)
    incoming: Counter[tuple[str, str]] = Counter()
    transaction_ids: dict[tuple[str, str], list[str]] = defaultdict(list)
    for transfer in inputs.observed_transfers:
        if transfer.source_account_id == transfer.destination_account_id:
            continue
        if transfer.source_account_id in members:
            # A sender-only account has activity in this currency but no inflow.
            incoming.setdefault((transfer.source_account_id, transfer.currency), 0)
        if transfer.destination_account_id in members:
            key = (transfer.destination_account_id, transfer.currency)
            incoming[key] += int(transfer.amount_minor)
            transaction_ids[key].append(transfer.transaction_id)

    observed = [
        (key, incoming[key], tuple(transaction_ids[key])) for key in sorted(incoming)
    ]
    exposures = []
    for run in sorted(inputs.hypotheses, key=lambda item: item.run_id):
        attributed: Counter[tuple[str, str]] = Counter()
        allocation_ids: dict[tuple[str, str], list[str]] = defaultdict(list)
        for allocation in run.allocations:
            transfer = allocation.transaction
            recipient = transfer.destination_account_id
            if (
                allocation.amount_minor > 0
                and recipient in members
                and transfer.source_account_id != recipient
            ):
                key = (recipient, transfer.currency)
                attributed[key] += int(allocation.amount_minor)
                allocation_ids[key].append(allocation.allocation_id)

        for key, incoming_minor, incoming_ids in observed:
            account_id, currency = key
            exposures.append(
                Exposure(
                    snapshot_id=inputs.snapshot_id,
                    ring_id=inputs.ring_id,
                    account_id=account_id,
                    run_id=run.run_id,
                    currency=currency,
                    observed_incoming_minor=incoming_minor,
                    exposure_minor=attributed[key],
                    incoming_transaction_ids=incoming_ids,
                    allocation_ids=tuple(sorted(allocation_ids.get(key, ()))),
                    evidence_ids=run.evidence_ids,
                    budget_exhausted=run.budget_exhausted,
                )
            )
    return tuple(exposures)
