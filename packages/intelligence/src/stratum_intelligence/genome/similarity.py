"""Compare Genome fingerprints and rank historical cases by exact cosine."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import fsum, isfinite, sqrt

from .normalization import NormalizedFingerprint, _utc_key


CandidateKey = tuple[str, str, str | None]


@dataclass(frozen=True)
class CosineComparison:
    score: float | None
    shared_dimensions: int
    total_dimensions: int

    @property
    def shared_fraction(self) -> float:
        return self.shared_dimensions / self.total_dimensions


@dataclass(frozen=True)
class SimilarityMatch:
    candidate: NormalizedFingerprint
    score: float
    shared_dimensions: int


def _validated_layout(fingerprint: NormalizedFingerprint) -> tuple[str, ...]:
    names = tuple(name for name, _ in fingerprint.raw.descriptors)
    if not names or len(names) != len(fingerprint.values) or len(set(names)) != len(names):
        raise ValueError("normalized fingerprint has an invalid descriptor layout")
    if any(
        value is not None and (type(value) not in (int, float) or not isfinite(value))
        for value in fingerprint.values
    ):
        raise ValueError("normalized descriptors must be finite numbers or missing")
    return names


def _same_profile(left: NormalizedFingerprint, right: NormalizedFingerprint) -> bool:
    return (
        left.descriptor_version == right.descriptor_version
        and left.raw.descriptor_version == right.raw.descriptor_version
        and left.raw.currency == right.raw.currency
    )


def _compare_values(
    left: tuple[float | None, ...], right: tuple[float | None, ...]
) -> CosineComparison:
    shared = [(a, b) for a, b in zip(left, right, strict=True) if a is not None and b is not None]
    if not shared:
        return CosineComparison(None, 0, len(left))
    left_scale = max(abs(a) for a, _ in shared)
    right_scale = max(abs(b) for _, b in shared)
    if not left_scale or not right_scale:
        return CosineComparison(None, len(shared), len(left))

    # Rescale each side before products to avoid overflow or underflow in its norm.
    scaled = [(a / left_scale, b / right_scale) for a, b in shared]
    dot = fsum(a * b for a, b in scaled)
    left_squares = fsum(a * a for a, _ in scaled)
    right_squares = fsum(b * b for _, b in scaled)
    score = dot / sqrt(left_squares * right_squares)
    return CosineComparison(max(-1.0, min(1.0, score)), len(shared), len(left))


def cosine_similarity(left: NormalizedFingerprint, right: NormalizedFingerprint) -> CosineComparison:
    """Use only descriptor positions measured on both sides of a compatible pair."""
    if not _same_profile(left, right):
        raise ValueError("fingerprints must share the normalization profile and currency")
    if _validated_layout(left) != _validated_layout(right):
        raise ValueError("fingerprints must share the same ordered descriptors")
    return _compare_values(left.values, right.values)


def _candidate_key(fingerprint: NormalizedFingerprint) -> CandidateKey:
    raw = fingerprint.raw
    return raw.ring_id, raw.snapshot_id, raw.run_id


def rank_similar(
    query: NormalizedFingerprint,
    candidates: Iterable[NormalizedFingerprint],
    *,
    limit: int | None = None,
    minimum_shared: int = 1,
    available_at: Mapping[CandidateKey, str] | None = None,
) -> tuple[SimilarityMatch, ...]:
    """Rank earlier snapshots exhaustively within the query's normalization profile."""
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("limit must be a nonnegative integer")
    if type(minimum_shared) is not int or minimum_shared < 1:
        raise ValueError("minimum_shared must be a positive integer")
    names = _validated_layout(query)
    query_cutoff = _utc_key(query.raw.as_of)
    same_snapshot = _candidate_key(query)[:2]
    seen = set()
    matches = []
    for candidate in candidates:
        if not _same_profile(query, candidate):
            continue
        key = _candidate_key(candidate)
        candidate_cutoff = _utc_key(candidate.raw.as_of)
        if key[:2] == same_snapshot or candidate_cutoff >= query_cutoff:
            continue
        if available_at is not None:
            recorded = available_at.get(key)
            if recorded is None:
                continue
            ready = _utc_key(recorded)
            if ready < candidate_cutoff:
                raise ValueError(f"fingerprint availability precedes its snapshot: {key}")
            if ready > query_cutoff:
                continue
        if key in seen:
            raise ValueError(f"duplicate fingerprint candidate: {key}")
        seen.add(key)
        if _validated_layout(candidate) != names:
            raise ValueError("fingerprints must share the same ordered descriptors")
        comparison = _compare_values(query.values, candidate.values)
        if comparison.score is not None and comparison.shared_dimensions >= minimum_shared:
            matches.append(SimilarityMatch(candidate, comparison.score, comparison.shared_dimensions))

    matches.sort(key=lambda match: (
        -match.score, -match.shared_dimensions, match.candidate.raw.ring_id,
        match.candidate.raw.snapshot_id, match.candidate.raw.run_id or "",
    ))
    return tuple(matches[:limit])
