"""Turn point-in-time Genome matches into cross-ring leads for review."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal

from ..genome.normalization import FingerprintVector, _utc_key
from ..genome.similarity import CandidateKey, Comparable, _vector, rank_similar


@dataclass(frozen=True)
class FingerprintReference:
    ring_id: str
    snapshot_id: str
    run_id: str | None
    as_of: str
    available_at: str


@dataclass(frozen=True)
class SimilarityLead:
    source: FingerprintReference
    target: FingerprintReference
    currency: str
    descriptor_version: str
    score: float
    shared_descriptors: tuple[str, ...]
    total_dimensions: int
    kind: ClassVar[Literal["similarity"]] = "similarity"
    review_required: ClassVar[Literal[True]] = True

    @property
    def source_ring_id(self) -> str:
        return self.source.ring_id

    @property
    def target_ring_id(self) -> str:
        return self.target.ring_id

    @property
    def shared_dimensions(self) -> int:
        return len(self.shared_descriptors)

    @property
    def shared_fraction(self) -> float:
        return self.shared_dimensions / self.total_dimensions


def _reference(vector: FingerprintVector, ready_at: str) -> FingerprintReference:
    return FingerprintReference(
        vector.ring_id, vector.snapshot_id, vector.run_id, vector.as_of, ready_at,
    )


def build_similarity_leads(
    query: Comparable,
    candidates: Iterable[Comparable],
    *,
    available_at: Mapping[CandidateKey, str],
    minimum_shared: int = 1,
    minimum_score: float | None = None,
    limit: int | None = None,
) -> tuple[SimilarityLead, ...]:
    """Review earlier cases known at the query's snapshot cutoff."""
    if minimum_score is not None and (
        type(minimum_score) not in (int, float)
        or not -1 <= minimum_score <= 1
    ):
        raise ValueError("minimum_score must be a finite number between -1 and 1")

    source_vector = _vector(query)
    source_key = source_vector.ring_id, source_vector.snapshot_id, source_vector.run_id
    ready_at = available_at.get(source_key)
    if ready_at is None:
        raise ValueError("query fingerprint has no recorded evidence availability")
    if _utc_key(ready_at) < _utc_key(source_vector.as_of):
        raise ValueError("query fingerprint availability precedes its snapshot")
    source = _reference(source_vector, ready_at)

    cross_ring = (
        candidate for candidate in map(_vector, candidates)
        if candidate.ring_id != source_vector.ring_id
    )
    matches = rank_similar(
        source_vector, cross_ring, limit=limit, minimum_shared=minimum_shared,
        available_at=available_at,
    )
    leads = []
    for match in matches:
        if minimum_score is not None and match.score < minimum_score:
            continue
        target_vector = _vector(match.candidate)
        shared = tuple(
            name for name, left, right in zip(
                source_vector.descriptor_names, source_vector.values, target_vector.values, strict=True,
            )
            if left is not None and right is not None
        )
        leads.append(SimilarityLead(
            source=source,
            target=_reference(target_vector, available_at[match.candidate_key]),
            currency=source_vector.currency,
            descriptor_version=source_vector.descriptor_version,
            score=match.score,
            shared_descriptors=shared,
            total_dimensions=len(source_vector.descriptor_names),
        ))
    return tuple(leads)
