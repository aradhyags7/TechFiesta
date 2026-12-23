"""Historical payment context for Aegis review within a single snapshot."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from ..spectra.inputs import ObservedTransfer, _timestamp_key
from ..spectra.pipeline import SpectraResult
from .participation import Participation, compute_participation


@dataclass(frozen=True)
class RecurringPayment:
    source_account_id: str
    destination_account_id: str
    amount_minor: int
    historical_ids: tuple[str, ...]
    continuation_ids: tuple[str, ...]


@dataclass(frozen=True)
class Behavior:
    participation: Participation
    review_start: str
    history_start: str | None
    historical_receipt_ids: tuple[str, ...]
    current_receipt_ids: tuple[str, ...]
    historical_payers: tuple[str, ...]
    current_payers: tuple[str, ...]
    payers_outside_flow: tuple[str, ...]
    historical_receipt_days: int
    recurring_payments: tuple[RecurringPayment, ...]

    @property
    def returning_payer_share(self) -> float | None:
        if not self.historical_payers or not self.current_payers:
            return None
        returning = set(self.historical_payers).intersection(self.current_payers)
        return len(returning) / len(self.current_payers)

    @property
    def merchant_like_history(self) -> bool | None:
        """A descriptive fixture heuristic for receipts across days and payers."""
        if self.historical_receipt_days < 3:
            return None
        return len(self.historical_payers) >= 3


def _day(transfer: ObservedTransfer) -> date:
    return date.fromisoformat(transfer.timestamp[:10])


def _daily_payments(
    transfers: list[ObservedTransfer],
) -> dict[tuple[str, str, int], dict[date, str]]:
    """Keep one reference per UTC date, direction and exact amount."""
    series: dict[tuple[str, str, int], dict[date, str]] = defaultdict(dict)
    for transfer in transfers:
        key = (
            transfer.source_account_id,
            transfer.destination_account_id,
            int(transfer.amount_minor),
        )
        series[key].setdefault(_day(transfer), transfer.transaction_id)
    return series


def _recurring_payments(
    history: list[ObservedTransfer], current: list[ObservedTransfer]
) -> tuple[RecurringPayment, ...]:
    series = _daily_payments(history)
    recent = _daily_payments(current)
    patterns = []
    for key, occurrences in sorted(series.items()):
        if len(occurrences) < 3:
            continue
        gaps = [(later - earlier).days for earlier, later in pairwise(occurrences)]
        regular = min(gaps) == max(gaps)
        monthly = all(28 <= gap <= 31 for gap in gaps)
        if not regular and not monthly:
            continue
        last = next(reversed(occurrences))
        continuations = []
        for day, transaction_id in recent.get(key, {}).items():
            gap = (day - last).days
            if gap == gaps[0] or (monthly and 28 <= gap <= 31):
                continuations.append(transaction_id)
                last = day
        patterns.append(
            RecurringPayment(*key, tuple(occurrences.values()), tuple(continuations))
        )
    return tuple(patterns)


def compute_behavior(spectra: SpectraResult) -> tuple[Behavior, ...]:
    """Compare earlier and review-period payments for each participation row."""
    transactions = {
        transfer.transaction_id: transfer for transfer in spectra.inputs.observed_transfers
    }
    starts: dict[str, str] = {}
    active: dict[tuple[str, str], set[str]] = defaultdict(set)
    for run in spectra.inputs.hypotheses:
        times = [transactions[tx_id].timestamp for tx_id in run.seed_transaction_ids]
        for allocation in run.allocations:
            transfer = allocation.transaction
            if (
                allocation.amount_minor <= 0
                or transfer.source_account_id == transfer.destination_account_id
            ):
                continue
            times.append(transfer.timestamp)
            active[run.run_id, transfer.currency].update(
                (transfer.source_account_id, transfer.destination_account_id)
            )
        starts[run.run_id] = min(times, key=_timestamp_key)

    rows = []
    for row in compute_participation(spectra):
        exposure = row.exposure
        account = exposure.account_id
        start = starts[exposure.run_id]
        cutoff = _timestamp_key(start)
        transfers = sorted(
            (transactions[tx_id] for item in row.interactions for tx_id in item.transaction_ids),
            key=lambda transfer: (_timestamp_key(transfer.timestamp), transfer.transaction_id),
        )
        history = [
            transfer for transfer in transfers if _timestamp_key(transfer.timestamp) < cutoff
        ]
        current = transfers[len(history):]
        previous_receipts = [t for t in history if t.destination_account_id == account]
        current_receipts = [t for t in current if t.destination_account_id == account]
        payers = {t.source_account_id for t in current_receipts}
        outside = payers - active[exposure.run_id, exposure.currency]
        rows.append(
            Behavior(
                participation=row,
                review_start=start,
                history_start=history[0].timestamp if history else None,
                historical_receipt_ids=tuple(t.transaction_id for t in previous_receipts),
                current_receipt_ids=tuple(t.transaction_id for t in current_receipts),
                historical_payers=tuple(sorted({t.source_account_id for t in previous_receipts})),
                current_payers=tuple(sorted(payers)),
                payers_outside_flow=tuple(sorted(outside)),
                historical_receipt_days=len({_day(t) for t in previous_receipts}),
                recurring_payments=_recurring_payments(history, current),
            )
        )
    return tuple(rows)
