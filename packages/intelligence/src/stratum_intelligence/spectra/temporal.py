"""Compute snapshot timing and holding times from explicit flow links."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from itertools import pairwise
from statistics import mean, median

from .inputs import SpectraInputs, _timestamp_key


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
SECOND = timedelta(seconds=1)


@dataclass(frozen=True)
class HoldingLink:
    """An internal input for a known incoming-to-outgoing allocation match."""

    run_id: str
    incoming_allocation_id: str
    outgoing_allocation_id: str
    amount_minor: int


@dataclass(frozen=True)
class HoldingSample:
    account_id: str
    currency: str
    elapsed_seconds: Fraction
    link: HoldingLink


@dataclass(frozen=True)
class HoldingTimes:
    link_count: int
    matched_minor: int
    mean_seconds: float
    median_seconds: float


@dataclass(frozen=True)
class TemporalFeatures:
    observed_event_count: int
    activity_span_seconds: float | None
    mean_interarrival_seconds: float | None
    median_interarrival_seconds: float | None
    holding_by_run: dict[str, dict[str, HoldingTimes]]


def _seconds(value: str) -> Fraction:
    second, fraction = _timestamp_key(value)
    return Fraction((second - EPOCH) // SECOND) + Fraction(f"0.{fraction}")


def summarize_holding(samples: Sequence[HoldingSample]) -> HoldingTimes:
    """Calculate statistics weighted by the matched amount of each link."""
    matched = sum(sample.link.amount_minor for sample in samples)
    if not matched:
        raise ValueError("holding summary needs at least one positively weighted sample")
    weighted_total = sum(sample.elapsed_seconds * sample.link.amount_minor for sample in samples)
    cumulative = 0
    for sample in sorted(samples, key=lambda item: item.elapsed_seconds):
        cumulative += sample.link.amount_minor
        if 2 * cumulative >= matched:
            return HoldingTimes(
                len(samples), matched, float(weighted_total / matched), float(sample.elapsed_seconds)
            )
    raise ValueError("holding summary needs at least one positively weighted sample")


def collect_holding_samples(
    inputs: SpectraInputs, *, holding_links: Iterable[HoldingLink] = ()
) -> tuple[HoldingSample, ...]:
    """Validate links and retain the matched samples for ring members at the cutoff."""
    links = tuple(holding_links)
    if not links:
        return ()
    cutoff = _seconds(inputs.as_of)
    members = set(inputs.ring_account_ids)
    allocations = {
        (run.run_id, allocation.allocation_id): allocation
        for run in inputs.hypotheses
        for allocation in run.allocations
    }
    incoming_used: Counter[tuple[str, str]] = Counter()
    outgoing_used: Counter[tuple[str, str]] = Counter()
    samples = []
    for link in links:
        incoming_key = (link.run_id, link.incoming_allocation_id)
        outgoing_key = (link.run_id, link.outgoing_allocation_id)
        incoming = allocations.get(incoming_key)
        outgoing = allocations.get(outgoing_key)
        if incoming is None or outgoing is None:
            raise ValueError(f"holding link references a missing allocation in run {link.run_id}")

        received = incoming.transaction
        sent = outgoing.transaction
        received_at = _seconds(received.timestamp)
        sent_at = _seconds(sent.timestamp)
        if max(received_at, sent_at) > cutoff:
            continue
        account_id = received.destination_account_id
        if (
            account_id != sent.source_account_id
            or received.source_account_id == account_id
            or sent.destination_account_id == account_id
        ):
            raise ValueError(
                "holding link must connect incoming and outgoing transfers at one account"
            )
        if received.currency != sent.currency or received.dataset_id != sent.dataset_id:
            raise ValueError("holding link transfers must share one currency and dataset")
        if sent_at < received_at:
            raise ValueError("holding link outgoing transfer precedes its incoming transfer")
        if type(link.amount_minor) is not int or link.amount_minor <= 0:
            raise ValueError("holding link amount must be positive integer minor units")
        incoming_used[incoming_key] += link.amount_minor
        outgoing_used[outgoing_key] += link.amount_minor
        if (
            incoming_used[incoming_key] > incoming.amount_minor
            or outgoing_used[outgoing_key] > outgoing.amount_minor
        ):
            raise ValueError("holding links exceed an allocation's attributed amount")

        if account_id in members:
            samples.append(HoldingSample(account_id, received.currency, sent_at - received_at, link))
    return tuple(samples)


def _holding_features(
    inputs: SpectraInputs, links: Iterable[HoldingLink]
) -> dict[str, dict[str, dict[str, HoldingTimes]]]:
    by_account: dict[str, dict[str, dict[str, HoldingTimes]]] = {
        account_id: {run.run_id: {} for run in inputs.hypotheses}
        for account_id in inputs.ring_account_ids
    }
    samples: dict[tuple[str, str, str], list[HoldingSample]] = defaultdict(list)
    for sample in collect_holding_samples(inputs, holding_links=links):
        samples[sample.account_id, sample.link.run_id, sample.currency].append(sample)
    for (account_id, run_id, currency), values in samples.items():
        by_account[account_id][run_id][currency] = summarize_holding(values)
    return by_account


def compute_temporal_features(
    inputs: SpectraInputs, *, holding_links: Iterable[HoldingLink] = ()
) -> dict[str, TemporalFeatures]:
    """Summarize observed timing and explicitly matched holding within a snapshot."""
    cutoff = _seconds(inputs.as_of)
    activity: dict[str, list[Fraction]] = {
        account_id: [] for account_id in inputs.ring_account_ids
    }
    for transfer in inputs.observed_transfers:
        time = _seconds(transfer.timestamp)
        if time > cutoff:
            continue
        for account_id in {transfer.source_account_id, transfer.destination_account_id}:
            if account_id in activity:
                activity[account_id].append(time)

    holding = _holding_features(inputs, holding_links)
    features = {}
    for account_id, times in activity.items():
        times.sort()
        gaps = [later - earlier for earlier, later in pairwise(times)]
        features[account_id] = TemporalFeatures(
            observed_event_count=len(times),
            activity_span_seconds=float(times[-1] - times[0]) if times else None,
            mean_interarrival_seconds=float(mean(gaps)) if gaps else None,
            median_interarrival_seconds=float(median(gaps)) if gaps else None,
            holding_by_run=holding[account_id],
        )
    return features
