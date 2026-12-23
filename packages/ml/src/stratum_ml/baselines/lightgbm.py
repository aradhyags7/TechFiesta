"""Supervised LightGBM training and scoring for the tabular baseline."""

from collections.abc import Iterable
from dataclasses import dataclass

import lightgbm as lgb
import numpy as np

from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION, AccountFeatureBatch, AccountFeatureRow
from stratum_ml.graphs.snapshot import utc_timestamp_key
from stratum_ml.training.split import ChronologicalSplit


@dataclass(frozen=True, slots=True)
class LightGBMConfig:
    boosting_rounds: int = 50
    min_data_in_leaf: int = 20
    min_data_in_bin: int = 3

    def __post_init__(self) -> None:
        for name in ("boosting_rounds", "min_data_in_leaf", "min_data_in_bin"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class LightGBMModel:
    booster: lgb.Booster
    model_version: str
    dataset_id: str
    currency: str
    feature_version: str
    training_label_cutoff: str
    training_positives: int
    training_negatives: int
    config: LightGBMConfig


@dataclass(frozen=True, slots=True)
class LightGBMAccountScore:
    account_id: str
    score: float


@dataclass(frozen=True, slots=True)
class LightGBMScoreBatch:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    model_version: str
    rows: tuple[LightGBMAccountScore, ...]


def _feature_matrix(rows: Iterable[AccountFeatureRow]) -> np.ndarray:
    vectors = []
    for row in rows:
        if len(row.values) != len(FEATURE_NAMES):
            raise ValueError(f"Wrong feature count for account {row.account_id!r}")
        vectors.append(tuple(np.nan if value is None else value for value in row.values))
    matrix = np.asarray(vectors, dtype=np.float64).reshape(len(vectors), len(FEATURE_NAMES))
    if np.isinf(matrix).any():
        raise ValueError("Features must be finite or missing")
    return matrix


def train_lightgbm(
    split: ChronologicalSplit,
    *,
    model_version: str,
    config: LightGBMConfig = LightGBMConfig(),
) -> LightGBMModel:
    """Fit with a fixed boosting-round limit against confirmed training targets."""
    if split.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {split.feature_version!r}")
    if not model_version.strip():
        raise ValueError("A model version is required")

    training_rows = split.train.supervised_examples
    targets = [example.target for example in training_rows]
    if set(targets) != {0, 1}:
        raise ValueError("LightGBM training requires confirmed positive and negative examples")

    training_data = lgb.Dataset(
        _feature_matrix(example.features for example in training_rows),
        label=np.asarray(targets, dtype=np.int32),
        feature_name=list(FEATURE_NAMES),
    )
    booster = lgb.train(
        {
            "objective": "binary",
            "device_type": "cpu",
            "learning_rate": 0.1,
            "num_leaves": 15,
            "min_data_in_leaf": config.min_data_in_leaf,
            "min_data_in_bin": config.min_data_in_bin,
            "use_missing": True,
            "zero_as_missing": False,
            "deterministic": True,
            "force_col_wise": True,
            "num_threads": 1,
            "seed": 42,
            "verbosity": -1,
        },
        training_data,
        num_boost_round=config.boosting_rounds,
    )
    return LightGBMModel(
        booster=booster,
        model_version=model_version,
        dataset_id=split.dataset_id,
        currency=split.currency,
        feature_version=split.feature_version,
        training_label_cutoff=split.boundaries.validation_start,
        training_positives=targets.count(1),
        training_negatives=targets.count(0),
        config=config,
    )


def prediction_matrix(model: LightGBMModel, batch: AccountFeatureBatch) -> np.ndarray:
    """Prepare the same validated matrix for scoring and explanations."""
    if batch.dataset_id != model.dataset_id or batch.currency != model.currency:
        raise ValueError("Scoring requires the same dataset and currency as training")
    if batch.feature_version != model.feature_version or batch.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {batch.feature_version!r}")
    if tuple(model.booster.feature_name()) != FEATURE_NAMES:
        raise ValueError("LightGBM model feature order does not match the registry")
    if utc_timestamp_key(batch.as_of) < utc_timestamp_key(model.training_label_cutoff):
        raise ValueError("Scoring cutoff precedes the training freeze")
    return _feature_matrix(batch.rows)


def score_lightgbm(model: LightGBMModel, batch: AccountFeatureBatch) -> LightGBMScoreBatch:
    """Score all rows from a compatible snapshot at or after the training freeze."""
    matrix = prediction_matrix(model, batch)

    rows = ()
    if batch.rows:
        scores = model.booster.predict(matrix, num_threads=1)
        rows = tuple(
            LightGBMAccountScore(row.account_id, float(score))
            for row, score in zip(batch.rows, scores, strict=True)
        )

    return LightGBMScoreBatch(
        dataset_id=batch.dataset_id,
        snapshot_id=batch.snapshot_id,
        as_of=batch.as_of,
        currency=batch.currency,
        feature_version=batch.feature_version,
        model_version=model.model_version,
        rows=rows,
    )
