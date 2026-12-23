"""Replaceable investigation runner interface."""

from abc import ABC, abstractmethod

from stratum_worker.models import InvestigationResult, WorkerJobRequest


class RunnerExecutionError(Exception):
    """Raised when an investigation runner fails to execute a job."""


class InvestigationRunner(ABC):
    """Interface for invoking an investigation pipeline for a validated job.

    The real AMLSim/intelligence/AFCE adapter remains unimplemented until its
    public interface is available. Do not duplicate engine logic here.
    """

    @abstractmethod
    def run(self, request: WorkerJobRequest) -> InvestigationResult:
        """Execute the investigation for the given validated WorkerJobRequest."""
