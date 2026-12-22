"""Provisional job lifecycle state machine."""

from stratum_worker.models import JobRecord, JobState
from stratum_worker.storage import JobStore

ALLOWED_TRANSITIONS: dict[JobState, frozenset[JobState]] = {
    JobState.ACCEPTED: frozenset({JobState.RUNNING, JobState.FAILED}),
    JobState.RUNNING: frozenset({JobState.SUCCEEDED, JobState.FAILED}),
    JobState.SUCCEEDED: frozenset(),
    JobState.FAILED: frozenset(),
}


class InvalidJobTransitionError(ValueError):
    """Raised when attempting an illegal job state transition."""


def transition_job(
    store: JobStore,
    job_id: str,
    target_state: JobState,
    *,
    result_ref: str | None = None,
    error_message: str | None = None,
) -> JobRecord:
    """Validate and persist a job lifecycle transition.

    Enforces durable-output rule: transitioning to SUCCEEDED requires a
    non-empty result_ref referencing durable persisted output.
    """
    current = store.get(job_id)
    allowed = ALLOWED_TRANSITIONS.get(current.state, frozenset())
    if target_state not in allowed:
        raise InvalidJobTransitionError(
            f"Invalid transition for job '{job_id}': {current.state.value} -> {target_state.value}"
        )
    if target_state is JobState.SUCCEEDED and (
        not isinstance(result_ref, str) or len(result_ref) < 1
    ):
        raise InvalidJobTransitionError(
            f"Job '{job_id}' cannot transition to succeeded without a non-empty result_ref"
        )

    updated = JobRecord(
        job_id=current.job_id,
        request=current.request,
        payload_sha256=current.payload_sha256,
        state=target_state,
        result_ref=result_ref if result_ref is not None else current.result_ref,
        error_message=error_message if error_message is not None else current.error_message,
    )
    return store.save(updated)
