"""Detect sustained shifts in historical network signals."""

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from fractions import Fraction
from statistics import median

from ..aegis.pipeline import AegisResult
from ..spectra.pipeline import _validator
from ..spectra.role_rules import MAX_HOLD_SECONDS
from ..spectra.temporal import _seconds
from .evolution import NetworkEvolution, SnapshotMetrics
from .intelligence import IntelligenceEvolution, SnapshotIntelligence, _run_assessments


@dataclass(frozen=True)
class ChangePointConfig:
    cadence: timedelta = timedelta(days=1)
    history_deltas: int = 7
    minimum_deltas: int = 3
    mad_multiplier: int = 6
    count_floor: int = 3
    role_share_floor: Fraction = Fraction(1, 4)

    def __post_init__(self) -> None:
        if self.cadence <= timedelta():
            raise ValueError("change-point cadence must be positive")
        if type(self.minimum_deltas) is not int or type(self.history_deltas) is not int:
            raise ValueError("change-point history sizes must be integers")
        if not 1 <= self.minimum_deltas <= self.history_deltas:
            raise ValueError("minimum_deltas must fit within history_deltas")
        if type(self.mad_multiplier) is not int or self.mad_multiplier < 1:
            raise ValueError("mad_multiplier must be a positive integer")
        if type(self.count_floor) is not int or self.count_floor < 1:
            raise ValueError("count_floor must be a positive integer")
        if not 0 < self.role_share_floor <= 1:
            raise ValueError("role_share_floor must be greater than zero and at most one")


@dataclass(frozen=True)
class SignalObservation:
    snapshot_id: str
    as_of: str
    window_start: str
    value: Fraction | None
    run_id: str | None = None


@dataclass(frozen=True)
class ChangeEvidence:
    previous: SignalObservation
    first_shift: SignalObservation
    baseline: tuple[SignalObservation, ...]
    typical_delta: Fraction
    threshold: Fraction
    initial_residual: Fraction

    @property
    def baseline_snapshot_ids(self) -> tuple[str, ...]:
        return tuple(observation.snapshot_id for observation in self.baseline)


@dataclass(frozen=True)
class ChangePoint:
    metric: str
    dimension: str
    evidence: ChangeEvidence
    confirmed_by: SignalObservation

    @property
    def direction(self) -> str:
        return "increase" if self.evidence.initial_residual > 0 else "decrease"


def _forwarding_counts(metrics: SnapshotMetrics, aegis: AegisResult, run_id: str) -> dict[str, int]:
    assessments = _run_assessments(aegis, run_id)
    run = next(run for run in aegis.spectra.inputs.hypotheses if run.run_id == run_id)
    if run.budget_exhausted:
        return {}
    allocations = {row.allocation_id: row.transaction for row in run.allocations}
    window_ids = {tx.transaction_id for tx in metrics.snapshot.observed_transfers}
    counts: dict[str, int] = defaultdict(int)
    for row in assessments.values():
        holds = [
            _seconds(allocations[link.outgoing_allocation_id].timestamp)
            - _seconds(allocations[link.incoming_allocation_id].timestamp)
            for link in row.behavior.participation.forwarding_links
            if allocations[link.outgoing_allocation_id].transaction_id in window_ids
        ]
        if holds:
            counts[row.exposure.currency] += any(hold <= MAX_HOLD_SECONDS for hold in holds)
    return dict(counts)


def _signal_values(
    metrics: SnapshotMetrics, point: SnapshotIntelligence | None, run_id: str | None
) -> dict[tuple[str, str], int | Fraction]:
    payers: dict[str, set[str]] = defaultdict(set)
    for transfer in metrics.snapshot.observed_transfers:
        if transfer.source_account_id != transfer.destination_account_id:
            payers[transfer.destination_account_id].add(transfer.source_account_id)
    values: dict[tuple[str, str], int | Fraction] = {
        ("transaction_count", ""): metrics.transaction_count,
        ("counterparty_pairs", ""): metrics.directed_edge_count,
        ("largest_fan_in", ""): max(map(len, payers.values()), default=0),
    }
    if point is None or point.aegis is None:
        return values

    roles = point.role_counts
    if roles:
        total = sum(roles.values())
        role_values = _validator("intelligence/account-role").schema["properties"]["role"]["enum"]
        values.update({
            ("role_share", role): Fraction(roles.get(role, 0), total) for role in role_values
        })
    if run_id is not None:
        values.update({
            ("verified_rapid_forwarding_accounts", currency): count
            for currency, count in _forwarding_counts(metrics, point.aegis, run_id).items()
        })
    return values


def _observations(
    metric: str,
    dimension: str,
    frames: Iterable[tuple[SnapshotMetrics, dict[tuple[str, str], int | Fraction], str | None]],
) -> Iterable[SignalObservation]:
    for metrics, values, run_id in frames:
        value = values.get((metric, dimension))
        yield SignalObservation(
            metrics.snapshot.snapshot_id,
            metrics.snapshot.as_of,
            metrics.snapshot.window_start,
            Fraction(value) if value is not None else None,
            run_id if metric == "verified_rapid_forwarding_accounts" else None,
        )


def _detect(
    metric: str, dimension: str, observations: Iterable[SignalObservation], config: ChangePointConfig
) -> Iterable[ChangePoint]:
    cadence = Fraction(config.cadence // timedelta(microseconds=1), 1_000_000)
    floor = Fraction(config.role_share_floor if metric == "role_share" else config.count_floor)
    history: deque[tuple[SignalObservation, SignalObservation, Fraction]] = deque(
        maxlen=config.history_deltas
    )
    previous = None
    pending = None
    for current in observations:
        if (
            previous is None or previous.value is None or current.value is None
            or _seconds(current.as_of) - _seconds(previous.as_of) != cadence
            or _seconds(current.window_start) - _seconds(previous.window_start) != cadence
        ):
            history.clear()
            pending = None
        elif pending is not None:
            # Check the next window against the trend that preceded the shift.
            residual = (
                current.value - previous.value + pending.initial_residual - pending.typical_delta
            )
            if abs(residual) >= pending.threshold and residual * pending.initial_residual > 0:
                yield ChangePoint(metric, dimension, pending, current)
            # Start a fresh baseline after a tested shift or a transient spike.
            history.clear()
            pending = None
        else:
            delta = current.value - previous.value
            if len(history) >= config.minimum_deltas:
                deltas = [value for _, _, value in history]
                typical = median(deltas)
                deviations = [abs(value - typical) for value in deltas]
                mad = median(deviations)
                threshold = max(floor, config.mad_multiplier * mad)
                residual = delta - typical
                if abs(residual) >= threshold and abs(residual) > max(deviations):
                    pending = ChangeEvidence(
                        previous=previous,
                        first_shift=current,
                        baseline=(history[0][0], *(end for _, end, _ in history)),
                        typical_delta=typical,
                        threshold=threshold,
                        initial_residual=residual,
                    )
            if pending is None:
                history.append((previous, current, delta))
        previous = current


def detect_change_points(
    evolution: NetworkEvolution | IntelligenceEvolution,
    *,
    runs_by_snapshot: Mapping[str, str] | None = None,
    config: ChangePointConfig = ChangePointConfig(),
) -> tuple[ChangePoint, ...]:
    """Compare observed and optional intelligence signals for one network series."""
    runs = runs_by_snapshot or {}
    if isinstance(evolution, IntelligenceEvolution):
        observed = evolution.observed
        points = {point.metrics.snapshot.snapshot_id: point for point in evolution.snapshots}
    else:
        observed = evolution
        points = {}
    snapshot_ids = {metrics.snapshot.snapshot_id for metrics in observed.snapshots}
    if runs.keys() - snapshot_ids:
        raise ValueError("AFCE run selection refers to an unknown snapshot")

    frames = []
    signals = set()
    for metrics in observed.snapshots:
        snapshot_id = metrics.snapshot.snapshot_id
        run_id = runs.get(snapshot_id)
        values = _signal_values(metrics, points.get(snapshot_id), run_id)
        frames.append((metrics, values, run_id))
        signals.update(values)
    changes = [
        change for metric, dimension in sorted(signals)
        for change in _detect(metric, dimension, _observations(metric, dimension, frames), config)
    ]
    return tuple(sorted(changes, key=lambda change: (
        _seconds(change.confirmed_by.as_of), change.metric, change.dimension,
    )))
