"""Concrete GraphSAGE MLInferenceAdapter backed by a saved checkpoint.

- Loads a saved ``GraphSAGEModel`` + ``InputStandardizer`` safely with ``weights_only=True``.
- Never refits preprocessing during inference.
- Never reads AMLSim ``truth/``, label, or provenance files.
- Calls ``stratum_ml.inference.handoff.prepare_worker_handoff(model, graph, ...)``
  to produce deterministic ``WorkerHandoff`` risk scores, embeddings, candidate rings,
  and AFCE seed hints.

NOTE: The current baseline checkpoint (``amlsim-24k-graphsage-std-v1``) was trained
with default ``positive_class_weight=1.0`` on an imbalanced 0.61% positive rate and
has weak precision/recall on held-out AMLSim test data (PR-AUC 0.003175, ROC-AUC
0.563571). Do not claim production-grade detection.
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import pathlib
from typing import Any

from .adapters import LoadedSnapshot, MLInferenceAdapter
from .errors import MLInferenceError


def load_graphsage_checkpoint(checkpoint_path: str | pathlib.Path) -> Any:
    """Safely load a saved ``GraphSAGEModel`` checkpoint (with ``InputStandardizer``)."""
    path = pathlib.Path(checkpoint_path)
    if not path.is_file():
        raise MLInferenceError(f"GraphSAGE checkpoint not found: '{path}'")

    try:
        import torch
        from stratum_ml.features import FEATURE_NAMES
        from stratum_ml.models.graphsage import DirectedGraphSAGE
        from stratum_ml.training.graphsage import (
            GraphSAGEConfig,
            GraphSAGEModel,
            InputStandardizer,
        )
    except ImportError as exc:
        raise MLInferenceError(
            f"ML runtime dependencies are unavailable for checkpoint loading: {exc}"
        ) from exc

    try:
        ckpt = torch.load(path, map_location="cpu", weights_only=True)
        config = GraphSAGEConfig(**ckpt["config"])
        network = DirectedGraphSAGE(
            2 * len(FEATURE_NAMES),
            config.hidden_channels,
            config.embedding_dim,
        )
        network.load_state_dict(ckpt["state_dict"])
        network.eval()
        std_data = ckpt.get("input_standardizer")
        standardizer = InputStandardizer(**std_data) if std_data is not None else None
        return GraphSAGEModel(
            model_version=str(ckpt["model_version"]),
            dataset_id=str(ckpt["dataset_id"]),
            currency=str(ckpt["currency"]),
            feature_version=str(ckpt["feature_version"]),
            training_label_cutoff=str(ckpt["training_label_cutoff"]),
            network=network,
            training_positives=int(ckpt.get("training_positives", 0)),
            training_negatives=int(ckpt.get("training_negatives", 0)),
            training_loss=tuple(float(v) for v in ckpt.get("training_loss", ())),
            config=config,
            input_standardizer=standardizer,
        )
    except Exception as exc:
        raise MLInferenceError(f"Failed to load GraphSAGE checkpoint '{path}': {exc}") from exc


class GraphSAGEMLAdapter(MLInferenceAdapter):
    """Concrete ``MLInferenceAdapter`` wrapping ``prepare_worker_handoff``."""

    def __init__(self, model: Any) -> None:
        self._model = model

    @classmethod
    def from_checkpoint(cls, checkpoint_path: str | pathlib.Path) -> "GraphSAGEMLAdapter":
        return cls(load_graphsage_checkpoint(checkpoint_path))

    def infer(self, snapshot: LoadedSnapshot, *, run_id: str, max_forward_gap_seconds: int = 600) -> Any:
        try:
            from stratum_ml.graphs.account_graph import AccountGraph
            from stratum_ml.inference.handoff import prepare_worker_handoff
        except ImportError as exc:
            raise MLInferenceError(
                f"stratum_ml runtime dependencies are unavailable: {exc}"
            ) from exc

        payload = snapshot.payload
        if isinstance(payload, AccountGraph):
            graph = payload
        elif isinstance(payload, Mapping) and isinstance(payload.get("account_graph"), AccountGraph):
            graph = payload["account_graph"]
        else:
            raise MLInferenceError(
                "LoadedSnapshot.payload must be an AccountGraph or contain 'account_graph'"
            )

        try:
            return prepare_worker_handoff(self._model, graph, max_forward_gap_seconds=max_forward_gap_seconds)
        except Exception as exc:
            raise MLInferenceError(
                f"GraphSAGE inference failed for snapshot '{snapshot.snapshot_id}' (run '{run_id}'): {exc}"
            ) from exc


def derive_candidate_afce_run_id(parent_run_id: str, ring_id: str) -> str:
    """Derive a deterministic, collision-resistant AFCE ``run_id`` per candidate."""
    if not isinstance(parent_run_id, str) or not parent_run_id.strip():
        raise MLInferenceError("parent run_id must be a non-empty string")
    if not isinstance(ring_id, str) or not ring_id.strip():
        raise MLInferenceError("candidate ring_id must be a non-empty string")
    digest = hashlib.sha256(
        f"{parent_run_id}\0{ring_id}".encode("utf-8")
    ).hexdigest()[:12]
    return f"{parent_run_id}-cand-{digest}"


def candidates_to_afce_inputs(
    handoff: Any,
    *,
    run_id: str,
    observed_at: str,
    max_candidates: int = 10,
    depth: int = 3,
    gap_seconds: int = 600,
    horizon_seconds: int = 1200,
    max_paths: int = 50,
    overlap_bps: int = 5000,
    max_states: int = 1000,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Map up to ``max_candidates`` seeded ``CandidateHandoff`` entries to AFCE inputs.

    Skips unseeded candidates and never fabricates candidates or seed transactions.
    Raises ``MLInferenceError`` if no seeded candidate is present.
    """
    if max_candidates < 1:
        raise ValueError("max_candidates must be >= 1")
    results: list[tuple[dict[str, Any], dict[str, Any]]] = []
    candidates = getattr(handoff, "candidates", ())
    for cand in sorted(
        candidates,
        key=lambda item: not getattr(item.hints, "has_supported_seed", False),
    ):
        seeds = tuple(getattr(cand.hints, "seed_transaction_ids", ()))
        if not seeds:
            continue
        ring = cand.ring
        candidate_run_id = (
            derive_candidate_afce_run_id(run_id, ring.ring_id)
            if max_candidates > 1
            else run_id
        )
        afce_request = {
            "schema_version": "1.0.0",
            "run_id": candidate_run_id,
            "snapshot_id": ring.snapshot_id,
            "ring_id": ring.ring_id,
            "seed_transaction_ids": list(seeds),
            "max_states": max_states,
        }
        afce_config = {
            "candidate": {
                "schema_version": "1.0.0",
                "snapshot_id": ring.snapshot_id,
                "ring_id": ring.ring_id,
                "account_ids": list(ring.account_ids),
                "score": float(ring.score),
            },
            "observed_at": observed_at,
            "depth": depth,
            "gap_seconds": gap_seconds,
            "horizon_seconds": horizon_seconds,
            "max_paths": max_paths,
            "overlap_bps": overlap_bps,
        }
        results.append((afce_request, afce_config))
        if len(results) >= max_candidates:
            break
    if not results:
        raise MLInferenceError(
            "WorkerHandoff produced no candidate ring with seed_transaction_ids for AFCE"
        )
    return results


def candidate_to_afce_inputs(
    handoff: Any,
    *,
    run_id: str,
    observed_at: str,
    depth: int = 3,
    gap_seconds: int = 600,
    horizon_seconds: int = 1200,
    max_paths: int = 50,
    overlap_bps: int = 5000,
    max_states: int = 1000,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Map the first seeded ``CandidateHandoff`` in ``WorkerHandoff`` to AFCE request + config.

    Never fabricates candidates or seed transactions; raises ``MLInferenceError``
    if no seeded candidate is present.
    """
    return candidates_to_afce_inputs(
        handoff,
        run_id=run_id,
        observed_at=observed_at,
        max_candidates=1,
        depth=depth,
        gap_seconds=gap_seconds,
        horizon_seconds=horizon_seconds,
        max_paths=max_paths,
        overlap_bps=overlap_bps,
        max_states=max_states,
    )[0]
