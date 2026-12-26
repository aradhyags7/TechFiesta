"""Stage 1 concrete IntelligenceAdapter wrapping Spectra and Aegis.

Scope (Stage 1 only):
- Runs ``stratum_intelligence.spectra.pipeline.run_spectra`` for account roles.
- Runs ``stratum_intelligence.aegis.pipeline.run_aegis`` for bystander assessments.
- Leaves ``operations``, ``network_links``, and ``timelines`` empty for later stages.
- Does not wire itself into ``PipelineInvestigationRunner`` yet.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .adapters import AFCEOutput, IntelligenceAdapter, IntelligenceOutput, LoadedSnapshot
from .errors import IntelligenceProcessingError, IntelligenceUnavailableError

_SPECTRA_KEYS = frozenset(
    {
        "candidate_ring",
        "snapshot",
        "graph",
        "transactions",
        "requests",
        "results",
        "allocations",
    }
)


def _build_spectra_payload(snapshot: LoadedSnapshot) -> dict[str, Any]:
    """Validate and extract the v1 Spectra fixture payload from ``LoadedSnapshot.payload``."""
    payload = snapshot.payload
    if not isinstance(payload, Mapping):
        raise IntelligenceProcessingError(
            "LoadedSnapshot.payload must be a mapping containing Spectra v1 inputs"
        )
    missing = sorted(_SPECTRA_KEYS - set(payload.keys()))
    if missing:
        raise IntelligenceProcessingError(
            f"LoadedSnapshot.payload is missing required Spectra keys: {missing}"
        )
    return {key: payload[key] for key in _SPECTRA_KEYS}


def build_spectra_payload(
    *,
    snapshot: LoadedSnapshot,
    afce_request: Mapping[str, Any],
    afce_config: Mapping[str, Any],
    afce_output: AFCEOutput,
) -> dict[str, Any]:
    """Assemble the 7-key v1 Spectra payload from real AFCE worker inputs/outputs.

    Never fabricates transactions, graph metadata, allocations, or results.
    """
    payload = snapshot.payload
    if not isinstance(payload, Mapping):
        raise IntelligenceProcessingError(
            "LoadedSnapshot.payload must be a mapping containing 'batch' and 'manifest'"
        )
    batch = payload.get("batch")
    manifest = payload.get("manifest")
    if not isinstance(batch, list) or not isinstance(manifest, Mapping):
        raise IntelligenceProcessingError(
            "LoadedSnapshot.payload must contain list 'batch' and mapping 'manifest'"
        )
    if "snapshot" not in manifest or "graph" not in manifest:
        raise IntelligenceProcessingError(
            "LoadedSnapshot.payload['manifest'] must contain 'snapshot' and 'graph'"
        )
    if "candidate" not in afce_config:
        raise IntelligenceProcessingError("afce_config must contain 'candidate'")
    return {
        "candidate_ring": dict(afce_config["candidate"]),
        "snapshot": dict(manifest["snapshot"]),
        "graph": dict(manifest["graph"]),
        "transactions": batch,
        "requests": [dict(afce_request)],
        "results": [dict(afce_output.result)],
        "allocations": [dict(a) for a in afce_output.allocations],
    }


def _normalize_aegis_evidence(afce_output: AFCEOutput) -> list[dict[str, Any]]:
    """Pass AFCE v1 ``investigation/evidence`` records cleanly to Aegis.

    Rejects non-mapping entries explicitly rather than silently dropping evidence.
    """
    evidence: list[dict[str, Any]] = []
    for idx, record in enumerate(afce_output.afce_evidence):
        if not isinstance(record, Mapping):
            raise IntelligenceProcessingError(
                f"afce_evidence[{idx}] must be a mapping conforming to investigation/evidence v1"
            )
        evidence.append(dict(record))
    return evidence


class StratumIntelligenceAdapter(IntelligenceAdapter):
    """Concrete Stage 1 adapter invoking Spectra (roles) and Aegis (bystanders)."""

    def process(
        self, afce_output: AFCEOutput, *, snapshot: LoadedSnapshot
    ) -> IntelligenceOutput:
        try:
            from stratum_intelligence.aegis.pipeline import run_aegis
            from stratum_intelligence.spectra.native_paths import NativeManifest
            from stratum_intelligence.spectra.pipeline import run_spectra
        except ImportError as exc:
            raise IntelligenceUnavailableError(
                f"stratum_intelligence runtime dependencies are unavailable: {exc}"
            ) from exc

        spectra_payload = _build_spectra_payload(snapshot)
        evidence = _normalize_aegis_evidence(afce_output)
        if (afce_output.native_manifest is None) != (afce_output.manifest_sha256 is None):
            raise IntelligenceProcessingError(
                "Incomplete native AFCE manifest handoff: native_manifest and manifest_sha256 must both be present or absent"
            )
        native_manifests = ()
        if afce_output.native_manifest is not None and afce_output.manifest_sha256 is not None:
            native_manifests = (
                NativeManifest(afce_output.native_manifest, afce_output.manifest_sha256),
            )

        try:
            spectra_result = run_spectra(spectra_payload, native_manifests=native_manifests)
            roles = tuple(spectra_result.account_roles())
            aegis_result = run_aegis(spectra_result)
            assessments = tuple(aegis_result.bystander_assessments(evidence=evidence))
        except Exception as exc:
            raise IntelligenceProcessingError(
                f"Spectra/Aegis execution failed for snapshot '{snapshot.snapshot_id}': {exc}"
            ) from exc

        return IntelligenceOutput(
            roles=roles,
            operations=(),
            network_links=(),
            timelines=(),
            bystander_assessments=assessments,
        )
