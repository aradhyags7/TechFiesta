"""Compare Genome fingerprints and rank historical cases by exact cosine."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import fsum, isfinite, sqrt

from .normalization import FingerprintVector, NormalizedFingerprint, _utc_key


CandidateKey = tuple[str, str, str | None]
Comparable = NormalizedFingerprint | FingerprintVector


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
    candidate: Comparable
    score: float
    shared_dimensions: int

    @property
    def candidate_key(self) -> CandidateKey:
        return _candidate_key(_vector(self.candidate))


def _vector(fingerprint: Comparable) -> FingerprintVector:
    if isinstance(fingerprint, NormalizedFingerprint):
        return fingerprint.comparison_vector
    return fingerprint


def _validated_layout(fingerprint: FingerprintVector) -> tuple[str, ...]:
    names = fingerprint.descriptor_names
    if not names or len(names) != len(fingerprint.values) or len(set(names)) != len(names):
        raise ValueError("normalized fingerprint has an invalid descriptor layout")
    if any(
        value is not None and (type(value) not in (int, float) or not isfinite(value))
        for value in fingerprint.values
    ):
        raise ValueError("normalized descriptors must be finite numbers or missing")
    return names


def _same_profile(left: FingerprintVector, right: FingerprintVector) -> bool:
    return (
        left.descriptor_version == right.descriptor_version
        and left.layout_version == right.layout_version
        and left.currency == right.currency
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


def cosine_similarity(left: Comparable, right: Comparable) -> CosineComparison:
    """Use only descriptor positions measured on both sides of a compatible pair."""
    left_vector, right_vector = _vector(left), _vector(right)
    if not _same_profile(left_vector, right_vector):
        raise ValueError("fingerprints must share the normalization profile and currency")
    if _validated_layout(left_vector) != _validated_layout(right_vector):
        raise ValueError("fingerprints must share the same ordered descriptors")
    return _compare_values(left_vector.values, right_vector.values)


def _candidate_key(fingerprint: FingerprintVector) -> CandidateKey:
    return fingerprint.ring_id, fingerprint.snapshot_id, fingerprint.run_id


def _match_order(match: SimilarityMatch) -> tuple[float, int, str, str, str]:
    ring_id, snapshot_id, run_id = match.candidate_key
    return -match.score, -match.shared_dimensions, ring_id, snapshot_id, run_id or ""


def rank_similar(
    query: Comparable,
    candidates: Iterable[Comparable],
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
    query_vector = _vector(query)
    names = _validated_layout(query_vector)
    query_cutoff = _utc_key(query_vector.as_of)
    same_snapshot = _candidate_key(query_vector)[:2]
    seen = set()
    matches = []
    for candidate in candidates:
        candidate_vector = _vector(candidate)
        if not _same_profile(query_vector, candidate_vector):
            continue
        key = _candidate_key(candidate_vector)
        candidate_cutoff = _utc_key(candidate_vector.as_of)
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
        if _validated_layout(candidate_vector) != names:
            raise ValueError("fingerprints must share the same ordered descriptors")
        comparison = _compare_values(query_vector.values, candidate_vector.values)
        if comparison.score is not None and comparison.shared_dimensions >= minimum_shared:
            matches.append(SimilarityMatch(candidate, comparison.score, comparison.shared_dimensions))

    matches.sort(key=_match_order)
    return tuple(matches[:limit])
