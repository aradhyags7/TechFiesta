"""Typed errors for the STRATUM investigation worker pipeline."""


class PipelineError(Exception):
    """Base error for investigation pipeline failures."""


class MissingDatasetError(PipelineError):
    """Raised when the requested dataset version or snapshot is unavailable."""


class InvalidJobConfigError(PipelineError):
    """Raised when job configuration fails pipeline consistency checks."""


class MLInferenceError(PipelineError):
    """Raised when ML inference or prepare_worker_handoff fails."""


class AFCEEngineUnavailableError(PipelineError):
    """Raised when the native Rust AFCE CLI binary is not available."""


class AFCEExecutionError(PipelineError):
    """Raised when the native Rust AFCE CLI fails, times out, or returns invalid output."""


class IntelligenceUnavailableError(PipelineError):
    """Raised when the intelligence processing package is unavailable on this branch."""


class IntelligenceProcessingError(PipelineError):
    """Raised when intelligence processing fails."""


class PersistenceError(PipelineError):
    """Raised when durable database persistence fails."""
