"""Adapter interfaces and safe subprocess AFCE boundary for the worker pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import json
import pathlib
import subprocess
from typing import Any

from .errors import (
    AFCEEngineUnavailableError,
    AFCEExecutionError,
    IntelligenceUnavailableError,
)


@dataclass(frozen=True)
class LoadedSnapshot:
    """Validated canonical dataset and snapshot context passed to ML inference."""

    dataset_id: str
    dataset_version: str
    snapshot_id: str
    as_of: str
    currency: str
    payload: Any = None


@dataclass(frozen=True)
class AFCEOutput:
    """Validated AFCE engine output including SearchMetrics and separated evidence."""

    run_id: str
    dataset_id: str
    snapshot_id: str
    currency: str
    result: dict[str, Any]
    metrics: dict[str, Any]
    lineage_ring_ids: dict[str, str] = field(default_factory=dict)
    afce_evidence: tuple[dict[str, Any], ...] = ()
    identifier_associations: tuple[dict[str, Any], ...] = ()
    allocations: tuple[dict[str, Any], ...] = ()
    native_manifest: dict[str, Any] | None = None
    manifest_sha256: str | None = None


@dataclass(frozen=True)
class IntelligenceOutput:
    """Structured intelligence records produced from AFCE output."""

    roles: tuple[dict[str, Any], ...] = ()
    operations: tuple[dict[str, Any], ...] = ()
    network_links: tuple[dict[str, Any], ...] = ()
    timelines: tuple[dict[str, Any], ...] = ()
    bystander_assessments: tuple[dict[str, Any], ...] = ()
    bystander_reasons: tuple[dict[str, Any], ...] = ()
    fingerprints: tuple[dict[str, Any], ...] = ()
    emergence_records: tuple[dict[str, Any], ...] = ()


class DatasetLoader(ABC):
    """Loads canonical dataset/snapshot data and validates consistency."""

    @abstractmethod
    def load(
        self, *, dataset_id: str, dataset_version: str, snapshot_id: str
    ) -> LoadedSnapshot:
        """Load and validate the requested snapshot."""


class MLInferenceAdapter(ABC):
    """Invokes ML inference (e.g., prepare_worker_handoff) for a loaded snapshot."""

    @abstractmethod
    def infer(self, snapshot: LoadedSnapshot, *, run_id: str) -> Any:
        """Return ML handoff output (risk scores, embeddings, candidate rings, seeds)."""


class AFCEEngineAdapter(ABC):
    """Boundary for invoking the native Rust AFCE engine."""

    @abstractmethod
    def run(self, request: dict[str, Any], *, snapshot: LoadedSnapshot) -> AFCEOutput:
        """Execute AFCE for a single structured engine/afce-request."""


class SubprocessAFCEAdapter(AFCEEngineAdapter):
    """Invokes ``stratum-cli afce`` safely via an argument list (no shell execution).

    Builds the 4-key CLI envelope expected by ``crates/stratum-cli/src/main.rs``:
    ``{"batch": [...], "manifest": {...}, "request": {...}, "config": {...}}``.
    Requires ``snapshot.payload`` to supply ``batch``, ``manifest``, and ``config``
    (never fabricates placeholder business data).
    """

    _REQUIRED_SNAPSHOT_KEYS = ("batch", "manifest", "config")

    def __init__(
        self,
        cli_path: str | pathlib.Path,
        *,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._cli_path = pathlib.Path(cli_path)
        self._timeout_seconds = timeout_seconds

    @classmethod
    def build_envelope(
        cls, request: dict[str, Any], *, snapshot: LoadedSnapshot
    ) -> dict[str, Any]:
        """Construct the ``stratum-cli afce`` JSON envelope from worker inputs."""
        if not isinstance(snapshot.payload, dict):
            raise AFCEExecutionError(
                "LoadedSnapshot.payload must be a dict containing 'batch', 'manifest', and 'config'"
            )
        missing = [k for k in cls._REQUIRED_SNAPSHOT_KEYS if k not in snapshot.payload]
        if missing:
            raise AFCEExecutionError(
                f"LoadedSnapshot.payload is missing required stratum-cli envelope keys: {missing}"
            )
        return {
            "batch": snapshot.payload["batch"],
            "manifest": snapshot.payload["manifest"],
            "request": request,
            "config": snapshot.payload["config"],
        }

    @staticmethod
    def parse_output(
        payload: Any, *, request: dict[str, Any], snapshot: LoadedSnapshot
    ) -> AFCEOutput:
        """Map ``stratum-cli afce`` stdout JSON into ``AFCEOutput``."""
        if not isinstance(payload, dict) or "v1" not in payload or not isinstance(payload["v1"], dict):
            raise AFCEExecutionError(
                "AFCE CLI output must be a JSON object containing a 'v1' object"
            )
        v1 = payload["v1"]
        if "result" not in v1 or "metrics" not in v1:
            raise AFCEExecutionError(
                "AFCE CLI 'v1' output must contain 'result' and 'metrics'"
            )
        raw_manifest = payload.get("manifest")
        if raw_manifest is not None and not isinstance(raw_manifest, dict):
            raise AFCEExecutionError(
                "AFCE CLI 'manifest' must be a JSON object when present"
            )
        manifest = raw_manifest if raw_manifest is not None else {}

        raw_sha = payload.get("manifest_sha256")
        if raw_sha is not None and (not isinstance(raw_sha, str) or not raw_sha.strip()):
            raise AFCEExecutionError(
                "AFCE CLI 'manifest_sha256' must be a non-empty string when present"
            )

        return AFCEOutput(
            run_id=str(request["run_id"]),
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            currency=snapshot.currency,
            result=v1["result"],
            metrics=v1["metrics"],
            lineage_ring_ids=dict(manifest.get("lineage_ring_ids", {})),
            afce_evidence=tuple(v1.get("evidence", ())),
            identifier_associations=tuple(manifest.get("identifier_associations", ())),
            allocations=tuple(v1.get("allocations", ())),
            native_manifest=dict(raw_manifest) if raw_manifest is not None else None,
            manifest_sha256=raw_sha,
        )

    def run(self, request: dict[str, Any], *, snapshot: LoadedSnapshot) -> AFCEOutput:
        if not self._cli_path.exists():
            raise AFCEEngineUnavailableError(
                f"Native AFCE CLI not found at '{self._cli_path}'. "
                "The Rust crates/stratum-cli implementation is not built on this machine."
            )

        envelope = self.build_envelope(request, snapshot=snapshot)

        try:
            proc = subprocess.run(
                [str(self._cli_path), "afce"],
                input=json.dumps(envelope),
                capture_output=True,
                text=True,
                timeout=self._timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AFCEExecutionError(
                f"AFCE CLI timed out after {self._timeout_seconds}s"
            ) from exc
        except OSError as exc:
            raise AFCEExecutionError(f"Failed to execute AFCE CLI: {exc}") from exc

        if proc.returncode != 0:
            raise AFCEExecutionError(
                f"AFCE CLI exited with code {proc.returncode}: {proc.stderr.strip()}"
            )

        raw = proc.stdout.strip()
        if not raw:
            raise AFCEExecutionError("AFCE CLI produced empty output")

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AFCEExecutionError(f"AFCE CLI produced malformed JSON: {exc}") from exc

        return self.parse_output(payload, request=request, snapshot=snapshot)


class IntelligenceAdapter(ABC):
    """Boundary for invoking Spectra/Aegis/Nexus/Chronos intelligence processing."""

    @abstractmethod
    def process(
        self, afce_output: AFCEOutput, *, snapshot: LoadedSnapshot
    ) -> IntelligenceOutput:
        """Process AFCE output into intelligence records."""


class UnavailableIntelligenceAdapter(IntelligenceAdapter):
    """Honest default when packages/intelligence contains only placeholders."""

    def process(
        self, afce_output: AFCEOutput, *, snapshot: LoadedSnapshot
    ) -> IntelligenceOutput:
        raise IntelligenceUnavailableError(
            "Intelligence processing package (packages/intelligence) is not implemented "
            "on this branch (contains placeholder .gitkeep files only)."
        )


class LineagePersistenceAdapter(ABC):
    """Durable persistence boundary backed by apps/api LineageRepository."""

    @abstractmethod
    def persist_run(
        self,
        *,
        snapshot: LoadedSnapshot,
        run_id: str,
        ml_output: Any,
        afce_output: AFCEOutput,
        intelligence_output: IntelligenceOutput,
    ) -> tuple[str, ...]:
        """Durably write all lineage records and return stable artifact references."""
