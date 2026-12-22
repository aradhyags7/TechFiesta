"""Describe observed payment timing and verified holding in a candidate ring."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from statistics import mean, median, pstdev

from ..spectra.inputs import FlowHypothesis, SpectraInputs
from ..spectra.pipeline import SpectraResult
from ..spectra.role_rules import MAX_HOLD_SECONDS
from ..spectra.temporal import (
    HoldingSample,
    HoldingTimes,
    _seconds,
    collect_holding_samples,
    summarize_holding,
)


@dataclass(frozen=True)
class ObservedTiming:
    currency: str
    event_count: int
    activity_span_seconds: float
    mean_interarrival_seconds: float | None
    median_interarrival_seconds: float | None
    interarrival_stddev_seconds: float | None
    burstiness: float | None


@dataclass(frozen=True)
class CurrencyHolding:
    currency: str
    timing: HoldingTimes
    rapid_matched_minor: int
    samples: tuple[HoldingSample, ...]

    @property
    def rapid_matched_share(self) -> float:
        return self.rapid_matched_minor / self.timing.matched_minor


@dataclass(frozen=True)
class RunTiming:
    hypothesis: FlowHypothesis
    holding_by_currency: tuple[CurrencyHolding, ...]


@dataclass(frozen=True)
class TimingDescriptors:
    spectra: SpectraResult
    observed: tuple[ObservedTiming, ...]
    runs: tuple[RunTiming, ...]


def _activity_summary(currency: str, times: list[Fraction]) -> ObservedTiming:
    ordered = sorted(times)
    gaps = [end - start for start, end in pairwise(ordered)]
    average = float(mean(gaps)) if gaps else None
    deviation = pstdev(gaps) if len(gaps) >= 2 else None
    burstiness = None
    if deviation is not None and average is not None and deviation + average > 0:
        burstiness = (deviation - average) / (deviation + average)
    return ObservedTiming(
        currency=currency,
        event_count=len(ordered),
        activity_span_seconds=float(ordered[-1] - ordered[0]),
        mean_interarrival_seconds=average,
        median_interarrival_seconds=float(median(gaps)) if gaps else None,
        interarrival_stddev_seconds=deviation,
        burstiness=burstiness,
    )


def _observed_timing(inputs: SpectraInputs) -> tuple[ObservedTiming, ...]:
    members = set(inputs.ring_account_ids)
    cutoff = _seconds(inputs.as_of)
    by_currency: dict[str, list[Fraction]] = defaultdict(list)
    for transfer in inputs.observed_transfers:
        source, destination = transfer.source_account_id, transfer.destination_account_id
        if source == destination or (source not in members and destination not in members):
            continue
        time = _seconds(transfer.timestamp)
        if time <= cutoff:
            by_currency[transfer.currency].append(time)
    return tuple(_activity_summary(currency, times) for currency, times in sorted(by_currency.items()))


def _holding_by_run(spectra: SpectraResult) -> tuple[RunTiming, ...]:
    groups: dict[str, dict[str, list[HoldingSample]]] = defaultdict(lambda: defaultdict(list))
    for sample in collect_holding_samples(spectra.inputs, holding_links=spectra.holding_links):
        groups[sample.link.run_id][sample.currency].append(sample)

    runs = []
    for hypothesis in sorted(spectra.inputs.hypotheses, key=lambda run: run.run_id):
        currencies = []
        for currency, samples in sorted(groups[hypothesis.run_id].items()):
            ordered = tuple(sorted(samples, key=lambda sample: (
                sample.link.incoming_allocation_id, sample.link.outgoing_allocation_id,
                sample.link.amount_minor,
            )))
            currencies.append(CurrencyHolding(
                currency=currency,
                timing=summarize_holding(ordered),
                rapid_matched_minor=sum(
                    sample.link.amount_minor for sample in ordered
                    if sample.elapsed_seconds <= MAX_HOLD_SECONDS
                ),
                samples=ordered,
            ))
        runs.append(RunTiming(hypothesis, tuple(currencies)))
    return tuple(runs)


def compute_timing_descriptors(spectra: SpectraResult) -> TimingDescriptors:
    """Measure observed timing and matched holds without pooling AFCE hypotheses."""
    return TimingDescriptors(spectra, _observed_timing(spectra.inputs), _holding_by_run(spectra))
