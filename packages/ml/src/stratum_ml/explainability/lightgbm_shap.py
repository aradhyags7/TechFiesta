"""TreeSHAP contributions on the binary LightGBM raw-margin scale."""

from dataclasses import dataclass
from math import fsum, isclose

import numpy as np

from stratum_ml.baselines.lightgbm import LightGBMModel, prediction_matrix
from stratum_ml.features import FEATURE_NAMES, AccountFeatureBatch, FeatureValue


@dataclass(frozen=True, slots=True)
class LightGBMFeatureContribution:
    feature_name: str
    feature_value: FeatureValue
    shap_value: float


@dataclass(frozen=True, slots=True)
class LightGBMAccountExplanation:
    account_id: str
    base_value: float
    raw_margin: float
    contributions: tuple[LightGBMFeatureContribution, ...]


@dataclass(frozen=True, slots=True)
class LightGBMExplanationBatch:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    model_version: str
    rows: tuple[LightGBMAccountExplanation, ...]


def explain_lightgbm(model: LightGBMModel, batch: AccountFeatureBatch) -> LightGBMExplanationBatch:
    """Explain scored accounts with the fitted booster's native TreeSHAP values.

    Each explanation must reconstruct the raw margin within 1e-10 absolute
    or relative tolerance. The original feature values retain their missingness.
    """
    matrix = prediction_matrix(model, batch)
    explanations = []
    if batch.rows:
        shap_rows = model.booster.predict(matrix, pred_contrib=True, num_threads=1)
        raw_margins = model.booster.predict(matrix, raw_score=True, num_threads=1)
        if shap_rows.shape != (len(batch.rows), len(FEATURE_NAMES) + 1) or raw_margins.shape != (len(batch.rows),):
            raise ValueError("Unexpected binary LightGBM contribution or raw margin shape")
        if not np.isfinite(shap_rows).all() or not np.isfinite(raw_margins).all():
            raise ValueError("LightGBM explanations require finite contributions and raw margins")

        for row, shap_row, margin in zip(batch.rows, shap_rows, raw_margins, strict=True):
            if not isclose(fsum(shap_row), margin, rel_tol=1e-10, abs_tol=1e-10):
                raise ValueError(f"SHAP contributions do not add up for account {row.account_id!r}")
            contributions = tuple(
                LightGBMFeatureContribution(name, value, float(shap_value))
                for name, value, shap_value in zip(FEATURE_NAMES, row.values, shap_row[:-1], strict=True)
            )
            explanations.append(LightGBMAccountExplanation(
                account_id=row.account_id,
                base_value=float(shap_row[-1]),
                raw_margin=float(margin),
                contributions=contributions,
            ))

    return LightGBMExplanationBatch(
        dataset_id=batch.dataset_id,
        snapshot_id=batch.snapshot_id,
        as_of=batch.as_of,
        currency=batch.currency,
        feature_version=batch.feature_version,
        model_version=model.model_version,
        rows=tuple(explanations),
    )
