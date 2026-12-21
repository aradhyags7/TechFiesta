"""Worker-facing ML output for a complete account graph snapshot."""

import hashlib
import json
from dataclasses import dataclass

from stratum_ml.discovery.leiden import CandidateRing, LeidenConfig, detect_candidate_rings
from stratum_ml.discovery.seeds import RingSeedHints, suggest_seed_transactions
from stratum_ml.graphs.account_graph import AccountGraph
from stratum_ml.training.graphsage import GraphSAGEModel, score_graphsage


@dataclass(frozen=True, slots=True)
class CandidateHandoff:
    ring: CandidateRing
    hints: RingSeedHints


@dataclass(frozen=True, slots=True)
class WorkerHandoff:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    model_version: str
    training_label_cutoff: str
    inference_result: dict[str, str | list[str]]
    risk_scores: tuple[dict[str, str | float], ...]
    embeddings: tuple[dict[str, str | list[float]], ...]
    candidates: tuple[CandidateHandoff, ...]


def prepare_worker_handoff(
    model: GraphSAGEModel,
    graph: AccountGraph,
    *,
    leiden: LeidenConfig = LeidenConfig(),
    max_seeds: int = 1,
    max_forward_gap_seconds: int = 600,
) -> WorkerHandoff:
    """Score one graph and prepare the corresponding v1 records and seed hints."""
    scores = score_graphsage(model, graph)
    if not scores.rows:
        raise ValueError("A worker inference result requires at least one scored account")
    discovery = detect_candidate_rings(graph, scores, config=leiden)
    hints = suggest_seed_transactions(
        graph, discovery, max_seeds=max_seeds, max_forward_gap_seconds=max_forward_gap_seconds
    )

    risk_scores = []
    embeddings = []
    score_ids = []
    for row in scores.rows:
        identity = json.dumps((scores.dataset_id, scores.snapshot_id, scores.currency, scores.model_version, row.account_id))
        score_id = "score-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()
        common = {"schema_version": "1.0.0", "account_id": row.account_id, "model_version": scores.model_version}
        risk_scores.append(dict(common, score_id=score_id, score=row.score, as_of=scores.as_of))
        embeddings.append(dict(common, vector=list(row.embedding)))
        score_ids.append(score_id)

    return WorkerHandoff(
        dataset_id=scores.dataset_id,
        snapshot_id=scores.snapshot_id,
        as_of=scores.as_of,
        currency=scores.currency,
        feature_version=scores.feature_version,
        model_version=scores.model_version,
        training_label_cutoff=model.training_label_cutoff,
        inference_result={
            "schema_version": "1.0.0", "snapshot_id": scores.snapshot_id,
            "model_version": scores.model_version, "score_ids": score_ids,
        },
        risk_scores=tuple(risk_scores),
        embeddings=tuple(embeddings),
        candidates=tuple(CandidateHandoff(ring, seed) for ring, seed in zip(discovery.rings, hints, strict=True)),
    )
