"""Attach point-in-time Spectra and Aegis results to Chronos evolution."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise

from ..aegis.assessment import Assessment
from ..aegis.pipeline import AegisResult, run_aegis
from ..spectra.inputs import _timestamp_key
from ..spectra.pipeline import SpectraResult
from ..spectra.role_rules import RoleProposal
from .evolution import NetworkEvolution, SnapshotMetrics
from .lineage import CommunityOverlap, CommunityRef


@dataclass(frozen=True)
class FlowConcentration:
    run_id: str
    currency: str
    attributed_incoming_minor: int
    largest_account_minor: int
    budget_exhausted: bool

    @property
    def largest_account_share(self) -> float | None:
        if not self.attributed_incoming_minor:
            return None
        return self.largest_account_minor / self.attributed_incoming_minor


@dataclass(frozen=True)
class SnapshotIntelligence:
    metrics: SnapshotMetrics
    aegis: AegisResult | None
    concentration: tuple[FlowConcentration, ...] = ()

    @property
    def community_ref(self) -> CommunityRef | None:
        if self.aegis is None:
            return None
        inputs = self.aegis.spectra.inputs
        return CommunityRef(inputs.snapshot_id, inputs.ring_id)

    @property
    def candidate_score(self) -> float | None:
        return self.aegis.spectra.inputs.candidate_score if self.aegis else None

    @property
    def role_counts(self) -> dict[str, int] | None:
        if self.aegis is None:
            return None
        counts = Counter(proposal.role for proposal in self.aegis.spectra.proposals.values())
        return dict(sorted(counts.items()))


@dataclass(frozen=True)
class RoleChange:
    account_id: str
    previous: RoleProposal
    current: RoleProposal


@dataclass(frozen=True)
class AccountAssessmentChange:
    previous: Assessment
    current: Assessment

    @property
    def incomplete(self) -> bool:
        return self.previous.exposure.budget_exhausted or self.current.exposure.budget_exhausted

    @property
    def exposure_change_minor(self) -> int | None:
        if self.incomplete:
            return None
        return self.current.exposure.exposure_minor - self.previous.exposure.exposure_minor

    @property
    def repeated_attributed_counterparty_change(self) -> int | None:
        if self.incomplete:
            return None
        before = self.previous.behavior.participation.repeated_attributed_counterparty_count
        after = self.current.behavior.participation.repeated_attributed_counterparty_count
        return after - before

    @property
    def rapid_forwarding_change_minor(self) -> int | None:
        before = self.previous.behavior.participation.rapid_forwarded_minor
        after = self.current.behavior.participation.rapid_forwarded_minor
        if self.incomplete or before is None or after is None:
            return None
        return after - before


@dataclass(frozen=True)
class ConcentrationChange:
    previous: FlowConcentration
    current: FlowConcentration

    @property
    def largest_account_share_change(self) -> float | None:
        if self.previous.budget_exhausted or self.current.budget_exhausted:
            return None
        before = self.previous.largest_account_share
        after = self.current.largest_account_share
        return after - before if before is not None and after is not None else None


@dataclass(frozen=True)
class RunComparison:
    accounts: tuple[AccountAssessmentChange, ...]
    previous_concentration: tuple[FlowConcentration, ...]
    current_concentration: tuple[FlowConcentration, ...]

    @property
    def concentration_changes(self) -> tuple[ConcentrationChange, ...]:
        before = {row.currency: row for row in self.previous_concentration}
        after = {row.currency: row for row in self.current_concentration}
        return tuple(
            ConcentrationChange(before[currency], after[currency])
            for currency in sorted(before.keys() & after.keys())
        )


@dataclass(frozen=True)
class IntelligenceChange:
    previous: SnapshotIntelligence
    current: SnapshotIntelligence
    continuation: CommunityOverlap | None = None

    def _same_ring(self) -> bool:
        before, after = self.previous.community_ref, self.current.community_ref
        if before is None or after is None:
            return False
        return before.ring_id == after.ring_id or (
            self.continuation is not None
            and self.continuation.previous == before
            and self.continuation.current == after
        )

    @property
    def candidate_score_change(self) -> float | None:
        before, after = self.previous.candidate_score, self.current.candidate_score
        if before is None or after is None or not self._same_ring():
            return None
        return after - before

    @property
    def role_changes(self) -> tuple[RoleChange, ...] | None:
        before, after = self.previous.aegis, self.current.aegis
        if before is None or after is None or not self._same_ring():
            return None
        old_roles, new_roles = before.spectra.proposals, after.spectra.proposals
        return tuple(
            RoleChange(account, old_roles[account], new_roles[account])
            for account in sorted(old_roles.keys() & new_roles.keys())
            if old_roles[account].role != new_roles[account].role
        )

    def compare_runs(self, previous_run_id: str, current_run_id: str) -> RunComparison:
        """Compare caller-selected hypotheses on the same ring at adjacent cutoffs."""
        before, after = self.previous.aegis, self.current.aegis
        if before is None or after is None or not self._same_ring():
            raise ValueError("run comparison needs intelligence for the same ring at both cutoffs")
        old = _run_assessments(before, previous_run_id)
        new = _run_assessments(after, current_run_id)
        return RunComparison(
            accounts=tuple(
                AccountAssessmentChange(old[key], new[key])
                for key in sorted(old.keys() & new.keys())
            ),
            previous_concentration=tuple(
                row for row in self.previous.concentration if row.run_id == previous_run_id
            ),
            current_concentration=tuple(
                row for row in self.current.concentration if row.run_id == current_run_id
            ),
        )


@dataclass(frozen=True)
class IntelligenceEvolution:
    observed: NetworkEvolution
    snapshots: tuple[SnapshotIntelligence, ...]
    changes: tuple[IntelligenceChange, ...]


def _run_assessments(result: AegisResult, run_id: str) -> dict[tuple[str, str], Assessment]:
    if not any(run.run_id == run_id for run in result.spectra.inputs.hypotheses):
        raise ValueError(f"unknown AFCE run {run_id} for snapshot {result.spectra.inputs.snapshot_id}")
    return {
        (row.exposure.account_id, row.exposure.currency): row
        for row in result.assessments
        if row.exposure.run_id == run_id
    }


def _concentration(assessments: tuple[Assessment, ...]) -> tuple[FlowConcentration, ...]:
    by_run_currency = defaultdict(list)
    for row in assessments:
        exposure = row.exposure
        by_run_currency[exposure.run_id, exposure.currency].append(exposure)
    return tuple(
        FlowConcentration(
            run_id=run_id,
            currency=currency,
            attributed_incoming_minor=sum(item.exposure_minor for item in exposures),
            largest_account_minor=max(item.exposure_minor for item in exposures),
            budget_exhausted=exposures[0].budget_exhausted,
        )
        for (run_id, currency), exposures in sorted(by_run_currency.items())
    )


def _attach(metrics: SnapshotMetrics, spectra: SpectraResult) -> SnapshotIntelligence:
    snapshot = metrics.snapshot
    inputs = spectra.inputs
    cutoff = _timestamp_key(snapshot.as_of)
    if inputs.graph_id != snapshot.graph_id or _timestamp_key(inputs.as_of) != cutoff:
        raise ValueError(f"Spectra graph or cutoff differs for snapshot {snapshot.snapshot_id}")
    first = _timestamp_key(snapshot.window_start)
    in_window = {
        transfer.transaction_id: transfer
        for transfer in inputs.observed_transfers
        if first < _timestamp_key(transfer.timestamp) <= cutoff
    }
    # Match Spectra against the original graph, including transfers outside the ring's metrics.
    if in_window != {row.transaction_id: row for row in snapshot.observed_transfers}:
        raise ValueError(f"Spectra transactions differ in the window for {snapshot.snapshot_id}")
    aegis = run_aegis(spectra)
    return SnapshotIntelligence(metrics, aegis, _concentration(aegis.assessments))


def enrich_evolution(
    evolution: NetworkEvolution,
    spectra_results: Iterable[SpectraResult],
    *,
    continuations: Iterable[CommunityOverlap] = (),
) -> IntelligenceEvolution:
    """Attach at most one candidate ring's evidence per snapshot in this series."""
    by_snapshot = {}
    snapshot_ids = {metrics.snapshot.snapshot_id for metrics in evolution.snapshots}
    for result in spectra_results:
        snapshot_id = result.inputs.snapshot_id
        if snapshot_id not in snapshot_ids:
            raise ValueError(f"unknown Chronos snapshot for Spectra result: {snapshot_id}")
        if snapshot_id in by_snapshot:
            raise ValueError(f"multiple Spectra results for snapshot {snapshot_id}")
        by_snapshot[snapshot_id] = result
    points = []
    for metrics in evolution.snapshots:
        result = by_snapshot.get(metrics.snapshot.snapshot_id)
        points.append(_attach(metrics, result) if result else SnapshotIntelligence(metrics, None))
    links = {(link.previous, link.current): link for link in continuations}
    return IntelligenceEvolution(
        evolution, tuple(points),
        tuple(
            IntelligenceChange(
                previous, current, links.get((previous.community_ref, current.community_ref)),
            )
            for previous, current in pairwise(points)
        ),
    )
