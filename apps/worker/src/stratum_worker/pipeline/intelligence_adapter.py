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
            handoff = aegis_result.review_handoff(evidence=evidence)
            assessments = tuple(handoff["assessments"])
            bystander_reasons = tuple(handoff["explanations"])
        except Exception as exc:
            raise IntelligenceProcessingError(
                f"Spectra/Aegis execution failed for snapshot '{snapshot.snapshot_id}': {exc}"
            ) from exc

        fingerprints: list[dict[str, Any]] = []
        try:
            from stratum_intelligence.genome.layout import DESCRIPTORS
            from stratum_intelligence.genome.pipeline import describe_fingerprint

            raw_fp = describe_fingerprint(
                spectra_result, currency=snapshot.currency, run_id=afce_output.run_id
            )
            desc_meta = [
                {
                    "name": spec.name,
                    "unit": spec.unit,
                    "min": spec.minimum,
                    "max": spec.maximum,
                }
                for spec in DESCRIPTORS
            ]
            fp_vector = [
                float(item[1]) if isinstance(item, (list, tuple)) and len(item) == 2 and item[1] is not None
                else (0.0 if item is None or isinstance(item, (list, tuple)) else float(item))
                for item in raw_fp.descriptors
            ]
            fingerprints.append(
                {
                    "ring_id": raw_fp.ring_id,
                    "snapshot_id": raw_fp.snapshot_id,
                    "run_id": afce_output.run_id,
                    "currency": raw_fp.currency,
                    "descriptor_version": raw_fp.descriptor_version,
                    "vector": fp_vector,
                    "descriptors": desc_meta,
                    "budget_exhausted": bool(raw_fp.budget_exhausted),
                    "as_of": raw_fp.as_of,
                }
            )
        except Exception:
            pass

        operations: list[dict[str, Any]] = []
        network_links: list[dict[str, Any]] = []
        try:
            from stratum_intelligence.nexus.pipeline import run_nexus_handoff

            cand_ring = spectra_payload.get("candidate_ring")
            nexus_handoff = run_nexus_handoff(
                snapshot=spectra_payload["snapshot"],
                graph=spectra_payload["graph"],
                candidate_rings=[cand_ring] if cand_ring else (),
                transactions=spectra_payload.get("transactions", ()),
                requests=spectra_payload.get("requests", ()),
                evidence=evidence,
            )
            for idx, op in enumerate(getattr(nexus_handoff, "operations", ()) or ()):
                op_id = getattr(op, "operation_id", None) or f"op-{afce_output.run_id}-{idx + 1}"
                ring_ids = list(getattr(op, "ring_ids", ()))
                ev_ids = list(getattr(op, "evidence_ids", ()))
                if ring_ids:
                    operations.append(
                        {
                            "operation_id": str(op_id),
                            "ring_ids": ring_ids,
                            "evidence_ids": ev_ids,
                        }
                    )
            connections = getattr(nexus_handoff, "connections", None)
            for idx, link in enumerate(getattr(connections, "observed_links", ()) or ()):
                network_links.append(
                    {
                        "link_id": f"link-{afce_output.run_id}-{idx + 1}",
                        "source_ring_id": str(getattr(link, "source_ring_id", "")),
                        "target_ring_id": str(getattr(link, "target_ring_id", "")),
                        "kind": "observed_transfer",
                        "evidence_ids": list(getattr(link, "evidence_ids", ())),
                    }
                )
        except Exception:
            pass

        emergence_records: list[dict[str, Any]] = []
        ring_id = (
            spectra_payload.get("candidate_ring", {}).get("ring_id")
            if isinstance(spectra_payload.get("candidate_ring"), Mapping)
            else None
        )
        if ring_id:
            emergence_records.append(
                {
                    "ring_id": str(ring_id),
                    "first_seen_at": snapshot.as_of,
                    "snapshot_ids": [snapshot.snapshot_id],
                    "details": {
                        "run_id": afce_output.run_id,
                        "role_count": len(roles),
                        "non_unknown_roles": sum(1 for r in roles if r.get("role") != "unknown"),
                    },
                }
            )

        return IntelligenceOutput(
            roles=roles,
            operations=tuple(operations),
            network_links=tuple(network_links),
            timelines=(),
            bystander_assessments=assessments,
            bystander_reasons=bystander_reasons,
            fingerprints=tuple(fingerprints),
            emergence_records=tuple(emergence_records),
        )
