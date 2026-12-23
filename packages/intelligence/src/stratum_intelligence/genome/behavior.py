"""Describe counterparties and Spectra role proportions for a candidate ring."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..spectra.inputs import FlowHypothesis, ObservedTransfer
from ..spectra.pipeline import SpectraResult, _validator


@dataclass(frozen=True)
class CounterpartyBehavior:
    currency: str
    transaction_count: int
    pair_count: int
    repeated_pair_count: int
    transactions_with_repeated_pairs: int
    reciprocal_pair_count: int
    external_counterparty_count: int

    @property
    def repeated_pair_share(self) -> float | None:
        return self.repeated_pair_count / self.pair_count if self.pair_count else None

    @property
    def repeated_transaction_share(self) -> float | None:
        if not self.transaction_count:
            return None
        return self.transactions_with_repeated_pairs / self.transaction_count

    @property
    def reciprocal_pair_share(self) -> float | None:
        return self.reciprocal_pair_count / self.pair_count if self.pair_count else None


@dataclass(frozen=True)
class RoleShare:
    role: str
    account_count: int
    proportion: float | None


@dataclass(frozen=True)
class CurrencyRoleMix:
    currency: str
    evidence_account_count: int
    roles: tuple[RoleShare, ...]


@dataclass(frozen=True)
class RunBehavior:
    hypothesis: FlowHypothesis
    counterparties: tuple[CounterpartyBehavior, ...]
    role_mix: tuple[CurrencyRoleMix, ...]


@dataclass(frozen=True)
class BehavioralDescriptors:
    spectra: SpectraResult
    observed: tuple[CounterpartyBehavior, ...]
    role_mix: tuple[RoleShare, ...]
    runs: tuple[RunBehavior, ...]


def _counterparties(
    members: set[str], transfers: Iterable[ObservedTransfer]
) -> tuple[CounterpartyBehavior, ...]:
    directions: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    for transfer in transfers:
        source, target = transfer.source_account_id, transfer.destination_account_id
        if source != target and (source in members or target in members):
            directions[transfer.currency][source, target] += 1

    rows = []
    for currency, directed in sorted(directions.items()):
        pairs: Counter[tuple[str, str]] = Counter()
        external = set()
        for (source, target), count in directed.items():
            pair = (source, target) if source < target else (target, source)
            pairs[pair] += count
            external.update(account for account in pair if account not in members)

        rows.append(CounterpartyBehavior(
            currency=currency,
            transaction_count=sum(pairs.values()),
            pair_count=len(pairs),
            repeated_pair_count=sum(count >= 2 for count in pairs.values()),
            transactions_with_repeated_pairs=sum(count for count in pairs.values() if count >= 2),
            reciprocal_pair_count=sum(
                (left, right) in directed and (right, left) in directed for left, right in pairs
            ),
            external_counterparty_count=len(external),
        ))
    return tuple(rows)


def _role_shares(
    labels: Sequence[str], roles: Iterable[str], member_count: int
) -> tuple[RoleShare, ...]:
    counts = Counter(roles)
    if counts.keys() - set(labels):
        raise ValueError("role proposal is outside the shared account-role vocabulary")
    counts["unknown"] += member_count - sum(counts.values())
    return tuple(
        RoleShare(label, counts[label], counts[label] / member_count if member_count else None)
        for label in labels
    )


def compute_behavioral_descriptors(spectra: SpectraResult) -> BehavioralDescriptors:
    """Keep observed interactions, attributed interactions and role evidence distinct."""
    inputs = spectra.inputs
    members = set(inputs.ring_account_ids)
    labels = _validator("intelligence/account-role").schema["properties"]["role"]["enum"]
    proposed_roles = (
        spectra.proposals[account].role for account in members if account in spectra.proposals
    )
    roles = _role_shares(labels, proposed_roles, len(members))
    evidence: dict[str, dict[str, dict[str, str]]] = defaultdict(lambda: defaultdict(dict))
    for account in members:
        proposal = spectra.proposals.get(account)
        if proposal is not None:
            for entry in proposal.evidence:
                evidence[entry.run_id][entry.currency][account] = entry.role

    runs = []
    for hypothesis in sorted(inputs.hypotheses, key=lambda item: item.run_id):
        # Several positive allocations can reference the same observed payment.
        attributed = {
            row.transaction.transaction_id: row.transaction
            for row in hypothesis.allocations
            if row.amount_minor > 0
        }
        role_mix = tuple(
            CurrencyRoleMix(currency, len(votes), _role_shares(labels, votes.values(), len(members)))
            for currency, votes in sorted(evidence[hypothesis.run_id].items())
        )
        runs.append(RunBehavior(hypothesis, _counterparties(members, attributed.values()), role_mix))

    observed = _counterparties(members, inputs.observed_transfers)
    return BehavioralDescriptors(spectra, observed, roles, tuple(runs))
