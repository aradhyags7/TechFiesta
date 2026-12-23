"""Candidate rings from a transaction graph weighted by GraphSAGE embeddings."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from math import fsum, hypot, isfinite
from typing import TYPE_CHECKING

import igraph
import leidenalg

from stratum_ml.graphs.account_graph import AccountGraph
from stratum_ml.graphs.snapshot import utc_timestamp_key

if TYPE_CHECKING:
    from stratum_ml.training.graphsage import GraphSAGEScoreBatch


@dataclass(frozen=True, slots=True)
class LeidenConfig:
    resolution: float = 1.0
    seed: int = 42

    def __post_init__(self) -> None:
        if not isfinite(self.resolution) or self.resolution < 0:
            raise ValueError("Resolution must be finite and nonnegative")
        if type(self.seed) is not int or not 0 <= self.seed < 2**31:
            raise ValueError("Seed must be a nonnegative signed 32-bit integer")


@dataclass(frozen=True, slots=True)
class CandidateRing:
    ring_id: str
    snapshot_id: str
    account_ids: tuple[str, ...]
    score: float

    def as_v1_record(self) -> dict[str, str | list[str] | float]:
        return {
            "schema_version": "1.0.0",
            "ring_id": self.ring_id,
            "snapshot_id": self.snapshot_id,
            "account_ids": list(self.account_ids),
            "score": self.score,
        }


@dataclass(frozen=True, slots=True)
class CandidateRingBatch:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    model_version: str
    config: LeidenConfig
    projected_edge_count: int
    rings: tuple[CandidateRing, ...]


def _normalized_embeddings(scores: GraphSAGEScoreBatch) -> dict[str, tuple[float, ...]]:
    normalized = {}
    dimensions = set()
    for row in scores.rows:
        if row.account_id in normalized:
            raise ValueError(f"Duplicate GraphSAGE score for account {row.account_id!r}")
        if not 0.0 <= row.score <= 1.0:
            raise ValueError(f"Expected a finite score in [0, 1] for account {row.account_id!r}")
        if not row.embedding or any(not isfinite(value) for value in row.embedding):
            raise ValueError(f"Expected a nonempty finite embedding for account {row.account_id!r}")
        dimensions.add(len(row.embedding))
        norm = hypot(*row.embedding)
        if not isfinite(norm):
            raise ValueError(f"Embedding norm is non-finite for account {row.account_id!r}")
        normalized[row.account_id] = tuple(value / norm for value in row.embedding) if norm else row.embedding

    if len(dimensions) > 1:
        raise ValueError("GraphSAGE embeddings must have the same dimension")
    return normalized


def detect_candidate_rings(
    graph: AccountGraph,
    scores: GraphSAGEScoreBatch,
    *,
    config: LeidenConfig = LeidenConfig(),
) -> CandidateRingBatch:
    """Run Leiden on observed account pairs with positive cosine similarity."""
    if (
        graph.dataset_id != scores.dataset_id
        or graph.snapshot_id != scores.snapshot_id
        or graph.currency != scores.currency
        or graph.feature_version != scores.feature_version
        or utc_timestamp_key(graph.as_of) != utc_timestamp_key(scores.as_of)
    ):
        raise ValueError("GraphSAGE scores must match the graph dataset, snapshot, cutoff, currency, and features")

    account_ids = graph.account_ids
    normalized = _normalized_embeddings(scores)
    if normalized.keys() != set(account_ids):
        raise ValueError("GraphSAGE scores must cover exactly the graph accounts")
    vectors = [normalized[account_id] for account_id in account_ids]
    pairs = {
        (min(source, destination), max(source, destination))
        for source, destination in zip(*graph.forward_edge_index, strict=True)
        if source != destination
    }
    edges = []
    weights = []
    for left, right in sorted(pairs):
        similarity = fsum(a * b for a, b in zip(vectors[left], vectors[right], strict=True))
        if similarity > 0:
            edges.append((left, right))
            weights.append(min(similarity, 1.0))

    rings = []
    if edges:
        projection = igraph.Graph(n=len(account_ids), edges=edges, directed=False)
        partition = leidenalg.find_partition(
            projection,
            leidenalg.RBConfigurationVertexPartition,
            weights=weights,
            resolution_parameter=config.resolution,
            seed=config.seed,
            n_iterations=-1,
        )
        scores_by_account = {row.account_id: row.score for row in scores.rows}
        for community in partition:
            if len(community) < 2:
                continue
            members = tuple(sorted(account_ids[index] for index in community))
            identity = json.dumps((graph.dataset_id, graph.snapshot_id, scores.model_version, members))
            ring_id = "ring-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()
            score = fsum(scores_by_account[account_id] for account_id in members) / len(members)
            rings.append(CandidateRing(ring_id, graph.snapshot_id, members, score))

    return CandidateRingBatch(
        dataset_id=graph.dataset_id,
        snapshot_id=graph.snapshot_id,
        as_of=graph.as_of,
        currency=graph.currency,
        feature_version=graph.feature_version,
        model_version=scores.model_version,
        config=config,
        projected_edge_count=len(edges),
        rings=tuple(sorted(rings, key=lambda ring: (-ring.score, ring.account_ids))),
    )
