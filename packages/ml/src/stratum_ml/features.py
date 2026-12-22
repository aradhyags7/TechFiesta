"""Versioned account features for a historical transaction snapshot."""

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from fractions import Fraction
from statistics import median

from stratum_ml.graphs.snapshot import TransactionSnapshot, Transfer, utc_timestamp_key


FEATURE_VERSION = "account-features-v1"
FEATURE_NAMES = (
    "in_count_24h",
    "out_count_24h",
    "in_count_7d",
    "out_count_7d",
    "in_amount_minor_7d",
    "out_amount_minor_7d",
    "unique_senders_7d",
    "unique_recipients_7d",
    "out_in_ratio_7d",
    "median_forward_delay_minutes_7d",
    "minutes_since_last_activity",
    "account_age_days",
)

TimestampKey = tuple[datetime, str]
TimedTransfer = tuple[TimestampKey, Transfer]
FeatureValue = int | float | None


@dataclass(frozen=True, slots=True)
class AccountFeatureRow:
    account_id: str
    values: tuple[FeatureValue, ...]

    def as_dict(self) -> dict[str, FeatureValue]:
        return dict(zip(FEATURE_NAMES, self.values, strict=True))


@dataclass(frozen=True, slots=True)
class AccountFeatureBatch:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    rows: tuple[AccountFeatureRow, ...]


@dataclass(slots=True)
class _AccountActivity:
    incoming: list[TimedTransfer] = field(default_factory=list)
    outgoing: list[TimedTransfer] = field(default_factory=list)
    last_activity: TimestampKey | None = None


def _window_start(cutoff: TimestampKey, window: timedelta) -> TimestampKey | None:
    whole_seconds, fraction = cutoff
    if whole_seconds - datetime.min < window:
        return None
    return whole_seconds - window, fraction


def _elapsed_seconds(start: TimestampKey, end: TimestampKey) -> float:
    whole_seconds = (end[0] - start[0]).total_seconds()
    if start[1] == end[1]:
        return whole_seconds
    fractional_seconds = Fraction(f"0.{end[1] or '0'}") - Fraction(f"0.{start[1] or '0'}")
    return float(Fraction(whole_seconds) + fractional_seconds)


def _forwarding_delay(activity: _AccountActivity) -> float | None:
    outgoing_times = [time for time, _ in activity.outgoing]
    delays = []
    for incoming_time, _ in activity.incoming:
        next_index = bisect_right(outgoing_times, incoming_time)
        if next_index < len(outgoing_times):
            delays.append(_elapsed_seconds(incoming_time, outgoing_times[next_index]) / 60)
    return median(delays) if delays else None


def _feature_row(
    account_id: str,
    activity: _AccountActivity,
    cutoff: TimestampKey,
    start_24h: TimestampKey | None,
    opened_at: str | None,
) -> AccountFeatureRow:
    incoming = activity.incoming
    outgoing = activity.outgoing
    inbound_minor = sum(transfer.amount_minor for _, transfer in incoming)
    outbound_minor = sum(transfer.amount_minor for _, transfer in outgoing)
    last_activity = activity.last_activity
    opened = utc_timestamp_key(opened_at) if opened_at is not None else None
    account_age = None
    if opened is not None and opened <= cutoff:
        account_age = _elapsed_seconds(opened, cutoff) / 86400

    return AccountFeatureRow(account_id, (
        sum(start_24h is None or time > start_24h for time, _ in incoming),
        sum(start_24h is None or time > start_24h for time, _ in outgoing),
        len(incoming),
        len(outgoing),
        inbound_minor,
        outbound_minor,
        len({transfer.source_account_id for _, transfer in incoming}),
        len({transfer.destination_account_id for _, transfer in outgoing}),
        outbound_minor / inbound_minor if inbound_minor else None,
        _forwarding_delay(activity),
        _elapsed_seconds(last_activity, cutoff) / 60 if last_activity is not None else None,
        account_age,
    ))


def build_account_features(
    snapshot: TransactionSnapshot,
    *,
    currency: str,
    account_ids: Iterable[str] = (),
    account_opened_at: Mapping[str, str] | None = None,
) -> AccountFeatureBatch:
    """Compute one row per visible account in the selected currency or supplied roster.

    The optional roster and opening times must be known at the snapshot cutoff.
    Both activity windows include the cutoff and exclude their start. Delay
    measures time from each receipt to its next strictly later outgoing transfer
    in the seven-day window. It describes timing and carries no fund attribution.
    """
    if re.fullmatch(r"[A-Z]{3}", currency) is None:
        raise ValueError(f"Expected a three-letter uppercase currency: {currency!r}")
    cutoff = utc_timestamp_key(snapshot.as_of)
    start_24h = _window_start(cutoff, timedelta(hours=24))
    start_7d = _window_start(cutoff, timedelta(days=7))
    activity = defaultdict(_AccountActivity)
    for transfer in snapshot.transfers:
        if transfer.currency != currency:
            continue
        event_time = utc_timestamp_key(transfer.timestamp)
        source = activity[transfer.source_account_id]
        destination = activity[transfer.destination_account_id]
        source.last_activity = event_time
        destination.last_activity = event_time
        if start_7d is None or event_time > start_7d:
            source.outgoing.append((event_time, transfer))
            destination.incoming.append((event_time, transfer))

    opening_times = account_opened_at or {}
    rows = tuple(
        _feature_row(account_id, activity[account_id], cutoff, start_24h, opening_times.get(account_id))
        for account_id in sorted(activity.keys() | set(account_ids))
    )
    return AccountFeatureBatch(
        dataset_id=snapshot.dataset_id,
        snapshot_id=snapshot.snapshot_id,
        as_of=snapshot.as_of,
        currency=currency,
        feature_version=FEATURE_VERSION,
        rows=rows,
    )
