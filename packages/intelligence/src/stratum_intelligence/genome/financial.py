"""Summarize observed and reconstructed financial patterns in a candidate ring."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from ..spectra.features import FlowAmounts
from ..spectra.inputs import FlowHypothesis, ObservedTransfer, SpectraInputs


@dataclass(frozen=True)
class MemberConcentration:
    total_minor: int
    largest_account_minor: int
    herfindahl_index: float | None

    @property
    def largest_account_share(self) -> float | None:
        if not self.total_minor:
            return None
        return self.largest_account_minor / self.total_minor


@dataclass(frozen=True)
class CurrencyFinancialDescriptors:
    currency: str
    boundary: FlowAmounts
    internal_minor: int
    incoming: MemberConcentration
    outgoing: MemberConcentration

    @property
    def gross_transfer_minor(self) -> int:
        """Count each included payment leg once."""
        return self.boundary.incoming_minor + self.boundary.outgoing_minor + self.internal_minor

    @property
    def boundary_balance_ratio(self) -> float | None:
        """Compare the smaller and larger boundary totals in this window."""
        incoming, outgoing = self.boundary.incoming_minor, self.boundary.outgoing_minor
        larger = max(incoming, outgoing)
        return min(incoming, outgoing) / larger if larger else None


@dataclass(frozen=True)
class RunFinancialDescriptors:
    hypothesis: FlowHypothesis
    by_currency: tuple[CurrencyFinancialDescriptors, ...]


@dataclass(frozen=True)
class FinancialDescriptors:
    inputs: SpectraInputs
    observed: tuple[CurrencyFinancialDescriptors, ...]
    runs: tuple[RunFinancialDescriptors, ...]


def _concentration(amounts: Counter[str]) -> MemberConcentration:
    total = sum(amounts.values())
    sum_squares = sum(amount * amount for amount in amounts.values())
    return MemberConcentration(
        total_minor=total,
        largest_account_minor=max(amounts.values(), default=0),
        herfindahl_index=sum_squares / (total * total) if total else None,
    )


def _by_currency(
    members: set[str], transfers: Iterable[tuple[ObservedTransfer, int]]
) -> tuple[CurrencyFinancialDescriptors, ...]:
    incoming: dict[str, Counter[str]] = defaultdict(Counter)
    outgoing: dict[str, Counter[str]] = defaultdict(Counter)
    internal: Counter[str] = Counter()
    for transfer, amount in transfers:
        source, target = transfer.source_account_id, transfer.destination_account_id
        if source == target:
            continue
        currency = transfer.currency
        from_member = source in members
        to_member = target in members
        if from_member:
            outgoing[currency][source] += amount
        if to_member:
            incoming[currency][target] += amount
        if from_member and to_member:
            internal[currency] += amount

    rows = []
    for currency in sorted(incoming.keys() | outgoing.keys()):
        credits = _concentration(incoming.get(currency, Counter()))
        debits = _concentration(outgoing.get(currency, Counter()))
        inside = internal[currency]
        rows.append(CurrencyFinancialDescriptors(
            currency=currency,
            boundary=FlowAmounts(credits.total_minor - inside, debits.total_minor - inside),
            internal_minor=inside,
            incoming=credits,
            outgoing=debits,
        ))
    return tuple(rows)


def compute_financial_descriptors(inputs: SpectraInputs) -> FinancialDescriptors:
    """Group the validated snapshot ledger and each AFCE hypothesis separately."""
    members = set(inputs.ring_account_ids)
    observed = _by_currency(
        members, ((transfer, int(transfer.amount_minor)) for transfer in inputs.observed_transfers)
    )
    runs = tuple(
        RunFinancialDescriptors(
            hypothesis,
            _by_currency(members, (
                (allocation.transaction, int(allocation.amount_minor))
                for allocation in hypothesis.allocations
            )),
        )
        for hypothesis in sorted(inputs.hypotheses, key=lambda item: item.run_id)
    )
    return FinancialDescriptors(inputs, observed, runs)
