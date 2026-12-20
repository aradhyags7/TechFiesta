"""Compute counterparty and fund-flow features for candidate ring accounts."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .inputs import ObservedTransfer, SpectraInputs


@dataclass(frozen=True)
class FlowAmounts:
    """Incoming and outgoing totals in the minor units of one currency."""

    incoming_minor: int
    outgoing_minor: int

    @property
    def net_retained_minor(self) -> int:
        return self.incoming_minor - self.outgoing_minor

    @property
    def pass_through_ratio(self) -> float | None:
        if not self.incoming_minor:
            return None
        return self.outgoing_minor / self.incoming_minor

    @property
    def retention_ratio(self) -> float | None:
        if not self.incoming_minor:
            return None
        return self.net_retained_minor / self.incoming_minor


@dataclass(frozen=True)
class AccountFeatures:
    in_degree: int
    out_degree: int
    counterparty_count: int
    observed_by_currency: dict[str, FlowAmounts]
    attributed_by_run: dict[str, dict[str, FlowAmounts]]


def _flow_amounts(
    account_ids: tuple[str, ...], transfers: Iterable[tuple[ObservedTransfer, int]]
) -> dict[str, dict[str, FlowAmounts]]:
    incoming = {account_id: Counter[str]() for account_id in account_ids}
    outgoing = {account_id: Counter[str]() for account_id in account_ids}

    for transfer, amount in transfers:
        if not amount:
            continue
        if transfer.destination_account_id in incoming:
            incoming[transfer.destination_account_id][transfer.currency] += amount
        if transfer.source_account_id in outgoing:
            outgoing[transfer.source_account_id][transfer.currency] += amount

    return {
        account_id: {
            currency: FlowAmounts(incoming[account_id][currency], outgoing[account_id][currency])
            for currency in sorted(incoming[account_id].keys() | outgoing[account_id].keys())
        }
        for account_id in account_ids
    }


def compute_features(inputs: SpectraInputs) -> dict[str, AccountFeatures]:
    """Calculate snapshot features, retaining attribution by run and currency."""
    account_ids = inputs.ring_account_ids
    senders: dict[str, set[str]] = {account_id: set() for account_id in account_ids}
    recipients: dict[str, set[str]] = {account_id: set() for account_id in account_ids}
    for transfer in inputs.observed_transfers:
        source = transfer.source_account_id
        destination = transfer.destination_account_id
        if source == destination:
            continue
        if destination in senders:
            senders[destination].add(source)
        if source in recipients:
            recipients[source].add(destination)

    observed = _flow_amounts(
        account_ids,
        ((transfer, transfer.amount_minor) for transfer in inputs.observed_transfers),
    )
    attributed = {
        hypothesis.run_id: _flow_amounts(
            account_ids,
            (
                (allocation.transaction, allocation.amount_minor)
                for allocation in hypothesis.allocations
            ),
        )
        for hypothesis in inputs.hypotheses
    }
    return {
        account_id: AccountFeatures(
            in_degree=len(senders[account_id]),
            out_degree=len(recipients[account_id]),
            counterparty_count=len(senders[account_id] | recipients[account_id]),
            observed_by_currency=observed[account_id],
            attributed_by_run={
                run_id: amounts[account_id] for run_id, amounts in attributed.items()
            },
        )
        for account_id in account_ids
    }
