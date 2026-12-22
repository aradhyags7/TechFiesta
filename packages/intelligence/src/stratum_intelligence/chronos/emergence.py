"""Retain an estimated onset and the observed timing of supporting evidence."""

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise

from ..spectra.inputs import _timestamp_key
from ..spectra.pipeline import _validator
from .change_points import ChangePoint, SignalObservation


@dataclass(frozen=True)
class ObservationAvailability:
    observation: SignalObservation
    available_at: str


@dataclass(frozen=True)
class Emergence:
    ring_id: str
    change: ChangePoint
    evidence_availability: tuple[ObservationAvailability, ...]
    evidence_ready_at: str
    detected_at: str | None

    @property
    def estimated_at(self) -> str:
        """Use the first shifted window's cutoff as the onset estimate."""
        return self.change.evidence.first_shift.as_of

    def to_v1_record(self) -> dict[str, str]:
        """Export an estimate with a recorded detection, verified against v1."""
        if self.detected_at is None:
            raise ValueError("a recorded detection time is required for the v1 emergence record")
        record = {
            "schema_version": "1.0.0",
            "ring_id": self.ring_id,
            "estimated_at": self.estimated_at,
            "detected_at": self.detected_at,
        }
        _validator("intelligence/emergence").validate(record)
        if _timestamp_key(self.detected_at) < _timestamp_key(self.evidence_ready_at):
            raise ValueError("detection time precedes evidence availability")
        return record


def _validate_timestamp(value: str) -> None:
    _validator("common/timestamp").validate({"schema_version": "1.0.0", "value": value})


def estimate_emergence(
    ring_id: str,
    change: ChangePoint,
    *,
    available_at: Mapping[str, str],
    detected_at: str | None = None,
) -> Emergence:
    """Build an emergence estimate using recorded availability for each observation.

    Each availability time covers the inputs to that signal at the snapshot,
    including its selected reconstruction where applicable.
    """
    if not isinstance(ring_id, str) or not ring_id:
        raise ValueError("ring_id must be nonempty")
    baseline = change.evidence.baseline
    if not baseline or baseline[-1] != change.evidence.previous:
        raise ValueError("change-point evidence must include the baseline through the previous window")
    observations = (*baseline, change.evidence.first_shift, change.confirmed_by)
    cutoffs = []
    evidence_availability = []
    for observation in observations:
        _validate_timestamp(observation.as_of)
        cutoff = _timestamp_key(observation.as_of)
        cutoffs.append(cutoff)
        availability = available_at.get(observation.snapshot_id)
        if availability is None:
            raise ValueError(f"missing evidence availability for snapshot {observation.snapshot_id}")
        _validate_timestamp(availability)
        if _timestamp_key(availability) < cutoff:
            raise ValueError(f"evidence availability precedes cutoff for snapshot {observation.snapshot_id}")
        evidence_availability.append(ObservationAvailability(observation, availability))

    if any(earlier >= later for earlier, later in pairwise(cutoffs)):
        raise ValueError("change-point observation cutoffs must advance through confirmation")
    if len({observation.snapshot_id for observation in observations}) != len(observations):
        raise ValueError("duplicate snapshot ID in change-point evidence")

    ready = max((item.available_at for item in evidence_availability), key=_timestamp_key)
    if detected_at is not None:
        _validate_timestamp(detected_at)
        if _timestamp_key(detected_at) < _timestamp_key(ready):
            raise ValueError("detection time precedes evidence availability")
    return Emergence(ring_id, change, tuple(evidence_availability), ready, detected_at)
