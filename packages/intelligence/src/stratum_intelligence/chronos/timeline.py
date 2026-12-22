"""Replay a synthetic Chronos timeline and export validated v1 records."""

import argparse
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from jsonschema import ValidationError

from ..spectra.inputs import Record, _timestamp_key
from ..spectra.pipeline import SpectraResult, _validator, run_spectra
from .change_points import ChangePoint, ChangePointConfig, detect_change_points
from .emergence import Emergence, _validate_timestamp, estimate_emergence
from .evolution import compute_evolution
from .intelligence import IntelligenceEvolution, enrich_evolution
from .lineage import CommunityRef, LineageStep, track_lineage
from .snapshots import HistoricalSnapshot, prepare_snapshots


@dataclass(frozen=True)
class RecordedDetection:
    metric: str
    dimension: str
    confirmation_snapshot_id: str
    detected_at: str

    def __post_init__(self) -> None:
        if (
            any(not isinstance(part, str) for part in self.key)
            or not self.metric
            or not self.confirmation_snapshot_id
        ):
            raise ValueError("recorded detection needs a metric, dimension and confirmation snapshot ID")
        _validate_timestamp(self.detected_at)

    @property
    def key(self) -> tuple[str, str, str]:
        return self.metric, self.dimension, self.confirmation_snapshot_id


@dataclass(frozen=True)
class ChronosTimeline:
    identity: CommunityRef
    lineage: tuple[LineageStep, ...]
    evolution: IntelligenceEvolution
    change_points: tuple[ChangePoint, ...]
    emergence: tuple[Emergence, ...]

    def timeline_record(self) -> dict[str, object]:
        record = {
            "schema_version": "1.0.0",
            "ring_id": self.identity.ring_id,
            "snapshot_ids": [
                point.metrics.snapshot.snapshot_id for point in self.evolution.snapshots
            ],
        }
        _validator("intelligence/timeline").validate(record)
        return record

    def emergence_records(self) -> list[dict[str, str]]:
        recorded = sorted(
            (item.to_v1_record() for item in self.emergence if item.detected_at is not None),
            key=lambda item: (
                _timestamp_key(item["detected_at"]), _timestamp_key(item["estimated_at"]),
            ),
        )
        # Two signals may produce the same four fields in the shared contract.
        unique = {(item["estimated_at"], item["detected_at"]): item for item in recorded}
        return list(unique.values())


def _resolve_emergence(
    identity: CommunityRef,
    changes: tuple[ChangePoint, ...],
    available_at: Mapping[str, str],
    detections: Iterable[RecordedDetection],
) -> tuple[Emergence, ...]:
    logged = {}
    for detection in detections:
        if detection.key in logged:
            raise ValueError(f"duplicate recorded detection: {detection.key}")
        logged[detection.key] = detection.detected_at

    estimates = []
    for change in changes:
        first = change.evidence.first_shift
        confirmation = change.confirmed_by
        key = (change.metric, change.dimension, confirmation.snapshot_id)
        required = (
            *change.evidence.baseline_snapshot_ids, first.snapshot_id, confirmation.snapshot_id,
        )
        if key in logged or all(snapshot_id in available_at for snapshot_id in required):
            estimates.append(estimate_emergence(
                identity.ring_id, change, available_at=available_at, detected_at=logged.pop(key, None)
            ))
    if logged:
        raise ValueError(f"recorded detection has no matching confirmed change: {next(iter(logged))}")
    return tuple(estimates)


def run_chronos(
    snapshots: Iterable[HistoricalSnapshot],
    candidate_rings: Iterable[Record],
    *,
    anchor: CommunityRef,
    spectra_results: Iterable[SpectraResult] = (),
    runs_by_snapshot: Mapping[str, str] | None = None,
    available_at: Mapping[str, str] | None = None,
    detections: Iterable[RecordedDetection] = (),
    change_config: ChangePointConfig = ChangePointConfig(),
) -> ChronosTimeline:
    """Build a timeline for the continued identity of the selected community."""
    lineage = track_lineage(snapshots, candidate_rings)
    communities = {community.ref: community for step in lineage for community in step.communities}
    if anchor not in communities:
        raise ValueError(f"timeline anchor is absent from lineage: {anchor}")
    identity = communities[anchor].identity
    members_by_snapshot = {
        community.ref.snapshot_id: community.account_ids
        for community in communities.values() if community.identity == identity
    }
    selected = [step.snapshot for step in lineage if step.snapshot.snapshot_id in members_by_snapshot]
    supporting_spectra = []
    for result in spectra_results:
        inputs = result.inputs
        ref = CommunityRef(inputs.snapshot_id, inputs.ring_id)
        if ref not in communities:
            raise ValueError(f"Spectra result has no matching candidate ring: {ref}")
        community = communities[ref]
        if (
            community.account_ids != frozenset(inputs.ring_account_ids)
            or community.candidate_score != inputs.candidate_score
        ):
            raise ValueError(f"Spectra candidate differs from the lineage candidate: {ref}")
        if community.identity == identity:
            supporting_spectra.append(result)

    evolution = enrich_evolution(
        compute_evolution(selected, members_by_snapshot=members_by_snapshot), supporting_spectra,
        continuations=(link for step in lineage for link in step.continuations),
    )
    changes = detect_change_points(evolution, runs_by_snapshot=runs_by_snapshot, config=change_config)
    availability = available_at or {}
    if availability.keys() - {step.snapshot.snapshot_id for step in lineage}:
        raise ValueError("evidence availability refers to an unknown Chronos snapshot")
    emergence = _resolve_emergence(identity, changes, availability, detections)
    return ChronosTimeline(identity, lineage, evolution, changes, emergence)


def replay_fixture(payload: Record) -> ChronosTimeline:
    """Read the local fixture envelope and run the standard timeline pipeline."""
    required = {"anchor", "snapshots", "transactions", "candidate_rings"}
    optional = {"window_days", "spectra", "runs_by_snapshot", "available_at", "detections"}
    if (
        not isinstance(payload, Mapping)
        or required - payload.keys()
        or payload.keys() - required - optional
    ):
        raise ValueError("expected a Chronos fixture with anchor, snapshots, transactions and candidate rings")
    for key in ("snapshots", "transactions", "candidate_rings", "spectra", "detections"):
        if not isinstance(payload.get(key, []), list):
            raise ValueError(f"Chronos fixture {key} must be an array")
    for key in ("anchor", "runs_by_snapshot", "available_at"):
        if not isinstance(payload.get(key, {}), Mapping):
            raise ValueError(f"Chronos fixture {key} must be an object")

    return run_chronos(
        prepare_snapshots(
            payload["transactions"], payload["snapshots"], window_days=payload.get("window_days", 7)
        ),
        payload["candidate_rings"],
        anchor=CommunityRef(**payload["anchor"]),
        spectra_results=(run_spectra(item) for item in payload.get("spectra", ())),
        runs_by_snapshot=payload.get("runs_by_snapshot"),
        available_at=payload.get("available_at"),
        detections=(RecordedDetection(**item) for item in payload.get("detections", ())),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="path to a synthetic Chronos fixture")
    args = parser.parse_args()
    try:
        result = replay_fixture(json.loads(args.fixture.read_bytes()))
        output = {"timeline": result.timeline_record(), "emergence": result.emergence_records()}
        print(json.dumps(output, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, ValidationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
