"""PipelineInvestigationRunner wiring dataset, ML, AFCE, intelligence, and persistence."""

from __future__ import annotations

from stratum_worker.models import InvestigationResult, WorkerJobRequest
from stratum_worker.jobs.runner import InvestigationRunner

from .adapters import (
    AFCEEngineAdapter,
    DatasetLoader,
    IntelligenceAdapter,
    LineagePersistenceAdapter,
    LoadedSnapshot,
    MLInferenceAdapter,
)
from .afce_input import load_daily_window_policy, prepare_afce_envelope_payload
from .errors import (
    AFCEEngineUnavailableError,
    AFCEExecutionError,
    IntelligenceProcessingError,
    IntelligenceUnavailableError,
    InvalidJobConfigError,
    MissingDatasetError,
    MLInferenceError,
    PersistenceError,
)


class PipelineInvestigationRunner(InvestigationRunner):
    """Executes the ordered investigation pipeline without fabricating missing outputs."""

    def __init__(
        self,
        *,
        dataset_loader: DatasetLoader,
        ml_adapter: MLInferenceAdapter,
        afce_adapter: AFCEEngineAdapter,
        intelligence_adapter: IntelligenceAdapter,
        persistence_adapter: LineagePersistenceAdapter,
        event_publisher: object | None = None,
        daily_window_policy_path: str | object | None = None,
    ) -> None:
        self._dataset_loader = dataset_loader
        self._ml_adapter = ml_adapter
        self._afce_adapter = afce_adapter
        self._intelligence_adapter = intelligence_adapter
        self._persistence_adapter = persistence_adapter
        self._event_publisher = event_publisher
        self._daily_window_policy_path = daily_window_policy_path

    def _emit_stage(
        self,
        stage: str,
        status: str,
        *,
        run_id: str,
        dataset_id: str,
        snapshot_id: str,
        case_id: str | None = None,
        error: str | None = None,
    ) -> None:
        if self._event_publisher is None:
            return
        publish = getattr(self._event_publisher, "publish_stage", None)
        if publish is None:
            return
        payload: dict[str, object] = {
            "stage": stage,
            "status": status,
            "run_id": run_id,
            "dataset_id": dataset_id,
            "snapshot_id": snapshot_id,
        }
        if case_id:
            payload["case_id"] = case_id
        if error:
            payload["error"] = error
        publish(payload)

    def run(self, request: WorkerJobRequest) -> InvestigationResult:
        run_id = request.configuration.get("run_id") or f"run-{request.job_id}"
        case_id = request.configuration.get("case_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise InvalidJobConfigError("configuration.run_id must be a non-empty string")

        self._emit_stage(
            "ingestion", "started",
            run_id=run_id, dataset_id=request.dataset_id,
            snapshot_id=request.snapshot_id, case_id=case_id,
        )
        try:
            load_kwargs: dict[str, Any] = {
                "dataset_id": request.dataset_id,
                "dataset_version": request.dataset_version,
                "snapshot_id": request.snapshot_id,
            }
            sim_overrides = {
                key: request.configuration[key]
                for key in ("scenario_id", "seed", "account_count", "event_count", "start_time")
                if request.configuration.get(key) is not None
            }
            if sim_overrides:
                from stratum_worker.pipeline.simulation_loader import SimulationDatasetLoader

                if isinstance(self._dataset_loader, SimulationDatasetLoader):
                    load_kwargs.update(sim_overrides)
            snapshot = self._dataset_loader.load(**load_kwargs)
        except MissingDatasetError as exc:
            self._emit_stage(
                "ingestion", "failed",
                run_id=run_id, dataset_id=request.dataset_id,
                snapshot_id=request.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise
        except Exception as exc:
            self._emit_stage(
                "ingestion", "failed",
                run_id=run_id, dataset_id=request.dataset_id,
                snapshot_id=request.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise MissingDatasetError(f"Failed to load snapshot '{request.snapshot_id}': {exc}") from exc
        self._emit_stage(
            "ingestion", "succeeded",
            run_id=run_id, dataset_id=request.dataset_id,
            snapshot_id=request.snapshot_id, case_id=case_id,
        )

        if (
            snapshot.dataset_id != request.dataset_id
            or snapshot.snapshot_id != request.snapshot_id
        ):
            raise InvalidJobConfigError(
                "Loaded snapshot does not match requested dataset_id/snapshot_id"
            )

        policy = (
            load_daily_window_policy(self._daily_window_policy_path)
            if self._daily_window_policy_path is not None
            or request.configuration.get("use_daily_window_policy")
            else None
        )

        self._emit_stage(
            "scoring", "started",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )
        try:
            if policy is not None:
                ml_output = self._ml_adapter.infer(
                    snapshot,
                    run_id=run_id,
                    max_forward_gap_seconds=min(policy["gap_seconds"], policy["horizon_seconds"]),
                )
            else:
                ml_output = self._ml_adapter.infer(snapshot, run_id=run_id)
        except MLInferenceError as exc:
            self._emit_stage(
                "scoring", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise
        except Exception as exc:
            self._emit_stage(
                "scoring", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise MLInferenceError(f"ML inference failed: {exc}") from exc
        self._emit_stage(
            "scoring", "succeeded",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )

        afce_snapshot = snapshot
        if "afce_config" in request.configuration:
            job_cfg = dict(request.configuration)
            if policy is not None and isinstance(job_cfg.get("afce_config"), dict):
                job_cfg["afce_config"] = {**policy, **job_cfg["afce_config"]}
            prepared = prepare_afce_envelope_payload(
                snapshot=snapshot,
                job_configuration=job_cfg,
            )
            afce_snapshot = LoadedSnapshot(
                dataset_id=snapshot.dataset_id,
                dataset_version=snapshot.dataset_version,
                snapshot_id=snapshot.snapshot_id,
                as_of=snapshot.as_of,
                currency=snapshot.currency,
                payload=prepared,
            )
            afce_request = request.configuration.get("afce_request") or {
                "schema_version": "1.0.0",
                "run_id": run_id,
                "snapshot_id": snapshot.snapshot_id,
                "ring_id": str(request.configuration.get("ring_id", "pending-seed")),
                "seed_transaction_ids": list(request.configuration.get("seed_transaction_ids", [])),
                "max_states": int(request.configuration.get("max_states", 1000)),
            }
        else:
            from stratum_worker.pipeline.ml_adapter import candidates_to_afce_inputs

            policy_dict = policy or {}
            trace_depth = 3 if snapshot.dataset_id == "sim-live-demo" else int(policy_dict.get("depth", 3))
            trace_max_states = 50000 if snapshot.dataset_id == "sim-live-demo" else 1000
            candidate_pairs = candidates_to_afce_inputs(
                ml_output,
                run_id=run_id,
                observed_at=snapshot.as_of,
                max_candidates=1,
                max_states=trace_max_states,
                depth=trace_depth,
                gap_seconds=int(policy_dict.get("gap_seconds", 600)),
                horizon_seconds=int(policy_dict.get("horizon_seconds", 1200)),
            )
            if candidate_pairs:
                afce_request, candidate_cfg = candidate_pairs[0]
                afce_snapshot = LoadedSnapshot(
                    dataset_id=snapshot.dataset_id,
                    dataset_version=snapshot.dataset_version,
                    snapshot_id=snapshot.snapshot_id,
                    as_of=snapshot.as_of,
                    currency=snapshot.currency,
                    payload={**snapshot.payload, "config": candidate_cfg},
                )
            else:
                afce_request = request.configuration.get("afce_request") or {
                    "schema_version": "1.0.0",
                    "run_id": run_id,
                    "snapshot_id": snapshot.snapshot_id,
                    "ring_id": str(request.configuration.get("ring_id", "pending-seed")),
                    "seed_transaction_ids": list(request.configuration.get("seed_transaction_ids", [])),
                    "max_states": int(request.configuration.get("max_states", 1000)),
                }

        self._emit_stage(
            "afce", "started",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )
        try:
            afce_output = self._afce_adapter.run(afce_request, snapshot=afce_snapshot)
        except (AFCEEngineUnavailableError, AFCEExecutionError) as exc:
            self._emit_stage(
                "afce", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise
        except Exception as exc:
            self._emit_stage(
                "afce", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise AFCEExecutionError(f"AFCE execution failed: {exc}") from exc
        self._emit_stage(
            "afce", "succeeded",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )

        intelligence_snapshot = snapshot
        if (
            isinstance(afce_snapshot.payload, dict)
            and "config" in afce_snapshot.payload
            and not (isinstance(snapshot.payload, dict) and "candidate_ring" in snapshot.payload)
        ):
            from stratum_worker.pipeline.intelligence_adapter import build_spectra_payload

            spectra_payload = build_spectra_payload(
                snapshot=afce_snapshot,
                afce_request=afce_request,
                afce_config=afce_snapshot.payload["config"],
                afce_output=afce_output,
            )
            all_rings = []
            for cand in getattr(ml_output, "candidates", ()) or ():
                ring = getattr(cand, "ring", None)
                if ring is not None and hasattr(ring, "as_v1_record"):
                    all_rings.append(ring.as_v1_record())
            intelligence_snapshot = LoadedSnapshot(
                dataset_id=snapshot.dataset_id,
                dataset_version=snapshot.dataset_version,
                snapshot_id=snapshot.snapshot_id,
                as_of=snapshot.as_of,
                currency=snapshot.currency,
                payload={**spectra_payload, **({"candidate_rings": all_rings} if all_rings else {})},
            )

        self._emit_stage(
            "intelligence", "started",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )
        try:
            intelligence_output = self._intelligence_adapter.process(
                afce_output, snapshot=intelligence_snapshot
            )
        except (IntelligenceUnavailableError, IntelligenceProcessingError) as exc:
            self._emit_stage(
                "intelligence", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise
        except Exception as exc:
            self._emit_stage(
                "intelligence", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise IntelligenceProcessingError(f"Intelligence processing failed: {exc}") from exc
        self._emit_stage(
            "intelligence", "succeeded",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )

        # Wire real multi-snapshot Chronos execution when references-only chronos_history is supplied.
        chronos_history = request.configuration.get("chronos_history")
        persisted_conn = getattr(self._persistence_adapter, "_conn", None)
        if chronos_history is not None and persisted_conn is not None:
            from dataclasses import replace
            from stratum_worker.pipeline.chronos_resolver import execute_chronos_history

            chronos_records = execute_chronos_history(
                persisted_conn,
                dataset_id=snapshot.dataset_id,
                chronos_history=chronos_history,
            )
            if chronos_records:
                existing = tuple(getattr(intelligence_output, "emergence_records", ()) or ())
                intelligence_output = replace(
                    intelligence_output,
                    emergence_records=existing + chronos_records,
                )

        self._emit_stage(
            "persistence", "started",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )
        try:
            artifact_refs = self._persistence_adapter.persist_run(
                snapshot=snapshot,
                run_id=run_id,
                ml_output=ml_output,
                afce_output=afce_output,
                intelligence_output=intelligence_output,
            )
        except PersistenceError as exc:
            self._emit_stage(
                "persistence", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise
        except Exception as exc:
            self._emit_stage(
                "persistence", "failed",
                run_id=run_id, dataset_id=snapshot.dataset_id,
                snapshot_id=snapshot.snapshot_id, case_id=case_id, error=str(exc),
            )
            raise PersistenceError(f"Durable persistence failed: {exc}") from exc
        self._emit_stage(
            "persistence", "succeeded",
            run_id=run_id, dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id, case_id=case_id,
        )

        if self._event_publisher is not None:
            generation = int(request.configuration.get("event_generation", 1))
            try:
                self._event_publisher.publish(  # type: ignore[attr-defined]
                    event_type="analysis.completed",
                    generation=generation,
                    run_id=run_id,
                    subject=run_id,
                )
                case_id = request.configuration.get("case_id")
                if case_id:
                    self._event_publisher.publish(  # type: ignore[attr-defined]
                        event_type="investigations.created",
                        generation=generation,
                        run_id=run_id,
                        subject=str(case_id),
                    )
            except Exception as exc:
                raise PersistenceError(f"Event publication failed after persistence: {exc}") from exc

        execution_metadata: dict[str, Any] = {
            "currency": snapshot.currency,
            "afce_evidence_count": len(afce_output.afce_evidence),
            "identifier_associations_count": len(afce_output.identifier_associations),
        }
        if isinstance(snapshot.payload, dict) and isinstance(snapshot.payload.get("batch"), list):
            execution_metadata["persisted_transaction_count"] = len(snapshot.payload["batch"])

        return InvestigationResult(
            job_id=request.job_id,
            run_id=run_id,
            dataset_id=snapshot.dataset_id,
            dataset_version=snapshot.dataset_version,
            snapshot_id=snapshot.snapshot_id,
            artifact_refs=artifact_refs,
            execution_metadata=execution_metadata,
        )
