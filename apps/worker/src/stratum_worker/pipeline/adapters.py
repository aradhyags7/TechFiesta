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


@dataclass(frozen=True)
class IntelligenceOutput:
    """Structured intelligence records produced from AFCE output."""

    roles: tuple[dict[str, Any], ...] = ()
    operations: tuple[dict[str, Any], ...] = ()
    network_links: tuple[dict[str, Any], ...] = ()
    timelines: tuple[dict[str, Any], ...] = ()
    bystander_assessments: tuple[dict[str, Any], ...] = ()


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
    """Invokes ``stratum-cli`` safely via an argument list (no shell execution)."""

    def __init__(
        self,
        cli_path: str | pathlib.Path,
        *,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._cli_path = pathlib.Path(cli_path)
        self._timeout_seconds = timeout_seconds

    def run(self, request: dict[str, Any], *, snapshot: LoadedSnapshot) -> AFCEOutput:
        if not self._cli_path.exists():
            raise AFCEEngineUnavailableError(
                f"Native AFCE CLI not found at '{self._cli_path}'. "
                "The Rust crates/stratum-cli implementation is not present on this branch."
            )

        try:
            proc = subprocess.run(
                [str(self._cli_path), "afce"],
                input=json.dumps(request),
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

        if not isinstance(payload, dict) or "result" not in payload or "metrics" not in payload:
            raise AFCEExecutionError(
                "AFCE CLI output must be a JSON object containing 'result' and 'metrics'"
            )

        return AFCEOutput(
            run_id=str(request["run_id"]),
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            currency=snapshot.currency,
            result=payload["result"],
            metrics=payload["metrics"],
            lineage_ring_ids=dict(payload.get("lineage_ring_ids", {})),
            afce_evidence=tuple(payload.get("afce_evidence", ())),
            identifier_associations=tuple(payload.get("identifier_associations", ())),
        )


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
