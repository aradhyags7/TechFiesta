"""STRATUM investigation worker pipeline and adapter boundaries."""

from .adapters import (
    AFCEEngineAdapter,
    AFCEOutput,
    DatasetLoader,
    IntelligenceAdapter,
    IntelligenceOutput,
    LineagePersistenceAdapter,
    LoadedSnapshot,
    MLInferenceAdapter,
    SubprocessAFCEAdapter,
    UnavailableIntelligenceAdapter,
)
from .amlsim_loader import AMLSimDatasetLoader
from .errors import (
    AFCEEngineUnavailableError,
    AFCEExecutionError,
    IntelligenceProcessingError,
    IntelligenceUnavailableError,
    InvalidJobConfigError,
    MissingDatasetError,
    MLInferenceError,
    PersistenceError,
    PipelineError,
)
from .intelligence_adapter import StratumIntelligenceAdapter, build_spectra_payload
from .ml_adapter import GraphSAGEMLAdapter, candidate_to_afce_inputs, load_graphsage_checkpoint
from .persistence_adapter import SQLiteLineagePersistenceAdapter
from .runner import PipelineInvestigationRunner

__all__ = [
    "AFCEEngineAdapter",
    "AFCEEngineUnavailableError",
    "AFCEExecutionError",
    "AFCEOutput",
    "AMLSimDatasetLoader",
    "DatasetLoader",
    "GraphSAGEMLAdapter",
    "IntelligenceAdapter",
    "IntelligenceOutput",
    "IntelligenceProcessingError",
    "IntelligenceUnavailableError",
    "InvalidJobConfigError",
    "LineagePersistenceAdapter",
    "LoadedSnapshot",
    "MLInferenceAdapter",
    "MLInferenceError",
    "MissingDatasetError",
    "PersistenceError",
    "PipelineError",
    "PipelineInvestigationRunner",
    "SQLiteLineagePersistenceAdapter",
    "StratumIntelligenceAdapter",
    "SubprocessAFCEAdapter",
    "UnavailableIntelligenceAdapter",
    "build_spectra_payload",
    "candidate_to_afce_inputs",
    "load_graphsage_checkpoint",
]
