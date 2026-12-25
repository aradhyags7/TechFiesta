"""Replay a synthetic Genome handoff and validate v1 fingerprint records."""

import argparse
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from jsonschema import ValidationError

from ..spectra.inputs import Record
from ..spectra.pipeline import SpectraResult, _validator, run_spectra
from ..spectra.temporal import HoldingLink
from .fingerprint import DESCRIPTOR_NAMES, DESCRIPTOR_VERSION, describe_fingerprint
from .layout import DESCRIPTORS
from .normalization import (
    FingerprintVector,
    GenomeNormalizer,
    NormalizedFingerprint,
    ReferenceFingerprint,
    _utc_key,
    fit_normalizer,
)
from .similarity import CandidateKey, SimilarityMatch, rank_similar


def _validate_profile(profile: GenomeNormalizer) -> None:
    if (
        profile.layout_version != DESCRIPTOR_VERSION
        or profile.descriptor_names != DESCRIPTOR_NAMES
        or len(profile.scales) != len(DESCRIPTOR_NAMES)
        or any(scale is not None and (not isfinite(scale) or scale <= 0) for scale in profile.scales)
    ):
        raise ValueError("normalization profile does not match the Genome v1 layout")


def _scaled_bound(bound: int | None, scale: float | None) -> float | None:
    if bound is None or scale is None:
        return None
    value = bound / scale
    return value if isfinite(value) else None


def descriptor_metadata(profile: GenomeNormalizer) -> dict[str, object]:
    """Describe every serialized vector position under a fitted version."""
    _validate_profile(profile)
    features = [
        {
            "name": descriptor.name,
            "kind": "descriptor",
            "unit": "normalized",
            "raw_unit": descriptor.unit,
            "scale": scale,
            "min": _scaled_bound(descriptor.minimum, scale),
            "max": _scaled_bound(descriptor.maximum, scale),
        }
        for descriptor, scale in zip(DESCRIPTORS, profile.scales, strict=True)
    ]
    features.extend(
        {
            "name": f"{descriptor.name}_available", "kind": "availability",
            "unit": "flag", "min": 0, "max": 1,
        }
        for descriptor in DESCRIPTORS
    )
    return {
        "schema_version": "1.0.0", "descriptor_version": profile.descriptor_version,
        "currency": profile.currency, "features": features,
    }


def load_fingerprint(
    record: Record, *, profile: GenomeNormalizer, as_of: str, run_id: str | None = None
) -> FingerprintVector:
    """Decode a v1 fingerprint under its fitted profile and snapshot context."""
    _validator("intelligence/fingerprint").validate(record)
    _validate_profile(profile)
    if record["descriptor_version"] != profile.descriptor_version:
        raise ValueError("fingerprint descriptor version does not match its normalization profile")
    if _utc_key(as_of) < _utc_key(profile.fit_cutoff):
        raise ValueError("fingerprint snapshot precedes normalization fit cutoff")
    if run_id is not None and (not isinstance(run_id, str) or not run_id):
        raise ValueError("fingerprint run_id must be a nonempty string when supplied")

    vector = record["vector"]
    size = len(DESCRIPTOR_NAMES)
    if len(vector) != 2 * size:
        raise ValueError("Genome v1 vector must contain 55 descriptors and 55 availability flags")
    try:
        finite = all(isfinite(value) for value in vector)
    except OverflowError as exc:
        raise ValueError("fingerprint vector must contain only finite numbers") from exc
    if not finite:
        raise ValueError("fingerprint vector must contain only finite numbers")

    values = []
    for value, flag, scale in zip(vector[:size], vector[size:], profile.scales, strict=True):
        if flag not in (0, 1):
            raise ValueError("fingerprint availability flags must be zero or one")
        if (flag == 0 and value != 0) or (flag == 1 and scale is None):
            raise ValueError("fingerprint value conflicts with its availability or fitted scale")
        values.append(float(value) if flag == 1 else None)

    return FingerprintVector(
        record["ring_id"], record["snapshot_id"], as_of, profile.currency, run_id,
        profile.layout_version, profile.descriptor_version, DESCRIPTOR_NAMES, tuple(values),
    )


def fingerprint_record(
    fingerprint: NormalizedFingerprint | FingerprintVector, *, profile: GenomeNormalizer
) -> dict[str, object]:
    """Export the fields of the shared v1 contract and check their Genome layout."""
    vector = fingerprint.comparison_vector if isinstance(fingerprint, NormalizedFingerprint) else fingerprint
    record = {
        "schema_version": "1.0.0",
        "ring_id": vector.ring_id,
        "snapshot_id": vector.snapshot_id,
        "descriptor_version": vector.descriptor_version,
        "vector": list(vector.vector),
    }
    if load_fingerprint(record, profile=profile, as_of=vector.as_of, run_id=vector.run_id) != vector:
        raise ValueError("fingerprint scope, order or values do not match its normalization profile")
    return record


@dataclass(frozen=True)
class GenomeCase:
    spectra: SpectraResult
    available_at: str
    run_id: str | None = None


@dataclass(frozen=True)
class GenomeHandoff:
    profile: GenomeNormalizer
    query: NormalizedFingerprint
    candidates: tuple[NormalizedFingerprint, ...]
    matches: tuple[SimilarityMatch, ...]
    available_at: Mapping[CandidateKey, str]

    def fingerprint_records(self) -> list[dict[str, object]]:
        ordered = sorted(
            (self.query, *self.candidates), key=lambda item: (item.raw.ring_id, item.raw.snapshot_id),
        )
        return [fingerprint_record(item, profile=self.profile) for item in ordered]


def run_genome_handoff(
    references: Iterable[GenomeCase],
    query: GenomeCase,
    candidates: Iterable[GenomeCase],
    *,
    currency: str,
    fit_cutoff: str,
    minimum_shared: int = 1,
    limit: int | None = None,
) -> GenomeHandoff:
    """Fit the historic scale and exercise the v1 export/import search path."""
    calibration = (
        ReferenceFingerprint(
            describe_fingerprint(case.spectra, currency=currency, run_id=case.run_id), case.available_at
        )
        for case in references
    )
    profile = fit_normalizer(calibration, fit_cutoff=fit_cutoff)
    seen = set(profile.reference_ids)
    availability = {}
    normalized = []
    decoded = []
    for case in (query, *candidates):
        raw = describe_fingerprint(case.spectra, currency=currency, run_id=case.run_id)
        key = raw.ring_id, raw.snapshot_id
        if key in seen:
            raise ValueError(f"handoff requires one fingerprint per ring and snapshot, outside the fit cohort: {key}")
        seen.add(key)
        if _utc_key(case.available_at) < _utc_key(raw.as_of):
            raise ValueError(f"fingerprint availability precedes its snapshot: {key}")
        availability[(*key, raw.run_id)] = case.available_at
        fingerprint = profile.transform(raw)
        record = fingerprint_record(fingerprint, profile=profile)
        normalized.append(fingerprint)
        decoded.append(load_fingerprint(record, profile=profile, as_of=raw.as_of, run_id=raw.run_id))

    matches = rank_similar(
        decoded[0], decoded[1:], limit=limit, minimum_shared=minimum_shared, available_at=availability
    )
    return GenomeHandoff(profile, normalized[0], tuple(normalized[1:]), matches, availability)


def _fixture_case(record: Record) -> GenomeCase:
    required = {"spectra", "available_at"}
    optional = {"run_id", "holding_links"}
    if (
        not isinstance(record, Mapping)
        or required - record.keys()
        or record.keys() - required - optional
    ):
        raise ValueError("expected a Genome fixture case with Spectra inputs and evidence availability")
    links = record.get("holding_links", [])
    if not isinstance(links, list):
        raise ValueError("Genome fixture holding_links must be an array")
    spectra = run_spectra(record["spectra"], holding_links=(HoldingLink(**link) for link in links))
    return GenomeCase(spectra, record["available_at"], record.get("run_id"))


def replay_fixture(payload: Record) -> GenomeHandoff:
    required = {"fit_cutoff", "currency", "references", "query", "candidates"}
    optional = {"minimum_shared", "limit"}
    if (
        not isinstance(payload, Mapping)
        or required - payload.keys()
        or payload.keys() - required - optional
    ):
        raise ValueError("expected a Genome fixture with a fit cutoff, currency, references, query and candidates")
    for key in ("references", "candidates"):
        if not isinstance(payload[key], list):
            raise ValueError(f"Genome fixture {key} must be an array")
    return run_genome_handoff(
        (_fixture_case(record) for record in payload["references"]),
        _fixture_case(payload["query"]),
        (_fixture_case(record) for record in payload["candidates"]),
        fit_cutoff=payload["fit_cutoff"],
        currency=payload["currency"],
        minimum_shared=payload.get("minimum_shared", 1),
        limit=payload.get("limit"),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="path to a synthetic Genome fixture")
    parser.add_argument("--include-metadata", action="store_true", help="include the ordered descriptor metadata")
    args = parser.parse_args()
    try:
        result = replay_fixture(json.loads(args.fixture.read_bytes()))
        output = {
            "fingerprints": result.fingerprint_records(),
            "matches": [
                {
                    "ring_id": match.candidate_key[0],
                    "snapshot_id": match.candidate_key[1],
                    "score": match.score,
                    "shared_dimensions": match.shared_dimensions,
                }
                for match in result.matches
            ],
        }
        if args.include_metadata:
            output["descriptor_metadata"] = descriptor_metadata(result.profile)
        print(json.dumps(output, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, ValidationError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
