"""Explainable, snapshot-scoped role proposals for candidate ring accounts."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from .features import FlowAmounts, compute_features
from .inputs import FlowHypothesis, ObservedTransfer, SpectraInputs, _timestamp_key
from .temporal import HoldingLink, HoldingTimes, compute_temporal_features


MIN_COVERAGE = 0.5
MIN_FORWARDING_SHARE = 0.8
MAX_HOLD_SECONDS = 300


@dataclass(frozen=True)
class RoleEvidence:
    run_id: str
    currency: str
    role: str
    confidence: float
    reason: str
    transaction_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class RoleProposal:
    role: str
    confidence: float
    reason: str
    evidence: tuple[RoleEvidence, ...]


@dataclass
class _Network:
    """Positive AFCE edges within a single run and currency."""

    incoming: dict[str, list[ObservedTransfer]] = field(default_factory=dict)
    outgoing: dict[str, list[ObservedTransfer]] = field(default_factory=dict)

    def upstream(self, edge: ObservedTransfer) -> list[ObservedTransfer]:
        arrival = _timestamp_key(edge.timestamp)
        return [
            previous
            for previous in self.incoming.get(edge.source_account_id, ())
            if previous.source_account_id != edge.source_account_id
            and previous.source_account_id != edge.destination_account_id
            and _timestamp_key(previous.timestamp) < arrival
        ]

    def bridge_context(
        self, arrival: ObservedTransfer, departure: ObservedTransfer
    ) -> list[ObservedTransfer]:
        departure_time = _timestamp_key(departure.timestamp)
        if _timestamp_key(arrival.timestamp) >= departure_time:
            return []
        before = self.upstream(arrival)
        after = [
            edge for edge in self.outgoing.get(departure.destination_account_id, ())
            if _timestamp_key(edge.timestamp) > departure_time
            and edge.destination_account_id != departure.source_account_id
            and edge.destination_account_id != departure.destination_account_id
        ]
        sources = {edge.source_account_id for edge in before}
        targets = {edge.destination_account_id for edge in after}
        if len(sources) >= 2 and len(targets) >= 2 and sources.isdisjoint(targets):
            return before + after
        return []


def _networks_by_currency(run: FlowHypothesis) -> dict[str, _Network]:
    # Split allocations on one observed transaction describe a single edge.
    edges = {
        allocation.transaction.transaction_id: allocation.transaction
        for allocation in run.allocations
        if allocation.amount_minor > 0
    }
    networks: dict[str, _Network] = defaultdict(_Network)
    for transaction_id in sorted(edges):
        edge = edges[transaction_id]
        network = networks[edge.currency]
        network.incoming.setdefault(edge.destination_account_id, []).append(edge)
        network.outgoing.setdefault(edge.source_account_id, []).append(edge)
    return networks


def _structural_role(
    network: _Network, account_id: str, totals: FlowAmounts, rapid_forwarding: bool
) -> tuple[str, str, list[ObservedTransfer]]:
    incoming = network.incoming.get(account_id, [])
    outgoing = network.outgoing.get(account_id, [])
    senders = {edge.source_account_id for edge in incoming}
    recipients = {edge.destination_account_id for edge in outgoing}
    if account_id in senders or account_id in recipients or senders & recipients:
        return "unknown", "Self-transfers or reciprocal flows obscure direction.", []
    if rapid_forwarding and (len(senders) > 1 or len(recipients) > 1):
        return "unknown", "Rapid forwarding overlaps a branching pattern.", []
    if len(senders) >= 2 and len(recipients) >= 2:
        return "unknown", "Both collection and distribution patterns are present.", []
    if len(senders) >= 2:
        # Reconvergence requires two distinct intermediaries with a common origin.
        branches: dict[str, ObservedTransfer] = {}
        for edge in incoming:
            for previous in network.upstream(edge):
                origin = previous.source_account_id
                other = branches.get(origin)
                if other and other.destination_account_id != edge.source_account_id:
                    return "consolidator", "Two earlier branches reconverge.", [other, previous]
                branches[origin] = previous
        return "collector", f"Received attributed transfers from {len(senders)} senders.", []
    if len(recipients) >= 2:
        return "distributor", f"Sent attributed transfers to {len(recipients)} recipients.", []
    if incoming and not totals.outgoing_minor:
        for edge in incoming:
            prior = network.upstream(edge)
            if prior:
                return "exit", "An observed path ends here at the snapshot cutoff.", prior[:1]
    if len(incoming) == len(outgoing) == 1:
        context = network.bridge_context(incoming[0], outgoing[0])
        if context:
            if rapid_forwarding:
                return "unknown", "Rapid forwarding overlaps a bridge.", context
            return "coordinator", "A structural bridge links two branching groups.", context
    if rapid_forwarding:
        return "pass_through", "Explicit links support rapid forwarding.", []
    return "unknown", "Insufficient directional evidence.", []


def _classify(
    account_id: str,
    network: _Network,
    observed: list[ObservedTransfer],
    totals: FlowAmounts,
    amounts: FlowAmounts | None,
    holding: HoldingTimes | None,
) -> tuple[str, float, str, list[ObservedTransfer]]:
    if amounts is None:
        payers = {edge.source_account_id for edge in observed}
        active = [
            payer for payer in payers if payer in network.incoming or payer in network.outgoing
        ]
        if not totals.outgoing_minor and len(payers) >= 3 and len(active) == 1:
            payer = active[0]
            return (
                "bystander",
                (len(payers) - 1) / len(payers),
                "Only one of several payers has attributed activity. Review exposure.",
                network.incoming.get(payer, []) + network.outgoing.get(payer, []),
            )
        return "unknown", 0.0, "No positive attribution or clear exposure pattern.", []

    coverage = (amounts.incoming_minor + amounts.outgoing_minor) / (
        totals.incoming_minor + totals.outgoing_minor
    )
    if coverage < MIN_COVERAGE:
        return "unknown", 0.0, "Attribution covers less than half the observed value.", []
    matched_share = 0.0
    if holding and holding.median_seconds <= MAX_HOLD_SECONDS:
        matched_share = holding.matched_minor / max(amounts.incoming_minor, amounts.outgoing_minor)
    role, reason, context = _structural_role(
        network, account_id, totals, matched_share >= MIN_FORWARDING_SHARE
    )
    if role == "pass_through":
        coverage = min(coverage, matched_share)
    return role, coverage if role != "unknown" else 0.0, reason, context


def propose_roles(
    inputs: SpectraInputs, *, holding_links: Iterable[HoldingLink] = ()
) -> dict[str, RoleProposal]:
    """Evaluate inputs from load_spectra_inputs across all reconstructions."""
    features = compute_features(inputs)
    timing = compute_temporal_features(inputs, holding_links=holding_links)
    observed: dict[str, dict[str, list[ObservedTransfer]]] = {
        account_id: defaultdict(list) for account_id in inputs.ring_account_ids
    }
    for transfer in inputs.observed_transfers:
        for account_id in {transfer.source_account_id, transfer.destination_account_id}:
            if account_id in observed:
                observed[account_id][transfer.currency].append(transfer)

    evidence: dict[str, list[RoleEvidence]] = {account_id: [] for account_id in observed}
    for run in sorted(inputs.hypotheses, key=lambda item: item.run_id):
        networks = _networks_by_currency(run)
        for account_id, currencies in observed.items():
            for currency, transfers in sorted(currencies.items()):
                if run.budget_exhausted:
                    role, score, reason, context = "unknown", 0.0, "AFCE budget exhausted.", []
                else:
                    role, score, reason, context = _classify(
                        account_id,
                        networks[currency],
                        transfers,
                        features[account_id].observed_by_currency[currency],
                        features[account_id].attributed_by_run[run.run_id].get(currency),
                        timing[account_id].holding_by_run[run.run_id].get(currency),
                    )
                ids = tuple(sorted({edge.transaction_id for edge in transfers + context}))
                evidence[account_id].append(
                    RoleEvidence(run.run_id, currency, role, score, reason, ids, run.evidence_ids)
                )

    proposals = {}
    for account_id, entries in evidence.items():
        roles = {entry.role for entry in entries}
        if not entries:
            role, score, reason = "unknown", 0.0, "No observed activity or reconstruction."
        elif len(roles) > 1:
            role, score, reason = "unknown", 0.0, "Runs or currencies give conflicting evidence."
        else:
            weakest = min(entries, key=lambda entry: entry.confidence)
            role, score, reason = weakest.role, weakest.confidence, weakest.reason
        proposals[account_id] = RoleProposal(role, score, reason, tuple(entries))
    return proposals
