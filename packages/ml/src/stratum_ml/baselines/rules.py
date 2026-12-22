"""L1 red flags with the feature values that support each outcome."""

from dataclasses import dataclass
from math import isfinite

from stratum_ml.features import (
    FEATURE_VERSION,
    AccountFeatureBatch,
    AccountFeatureRow,
    FeatureValue,
)


RULE_VERSION = "l1-rules-v1"


@dataclass(frozen=True, slots=True)
class RuleThresholds:
    max_forward_delay_minutes: float = 60.0
    min_pass_through_ratio: float = 0.80
    min_transfer_count_24h: int = 10

    def __post_init__(self) -> None:
        if not isfinite(self.max_forward_delay_minutes) or self.max_forward_delay_minutes <= 0:
            raise ValueError("Maximum forwarding delay must be finite and positive")
        if not 0 < self.min_pass_through_ratio <= 1:
            raise ValueError("Minimum pass-through ratio must be in (0, 1]")
        if type(self.min_transfer_count_24h) is not int or self.min_transfer_count_24h < 1:
            raise ValueError("Minimum 24-hour transfer count must be a positive integer")


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    rule_id: str
    triggered: bool | None
    features: tuple[tuple[str, FeatureValue], ...]


@dataclass(frozen=True, slots=True)
class AccountRuleScore:
    account_id: str
    score: float
    evaluations: tuple[RuleEvaluation, ...]

    @property
    def triggered_rules(self) -> tuple[str, ...]:
        return tuple(evaluation.rule_id for evaluation in self.evaluations if evaluation.triggered is True)


@dataclass(frozen=True, slots=True)
class RuleBaselineBatch:
    dataset_id: str
    snapshot_id: str
    as_of: str
    currency: str
    feature_version: str
    rule_version: str
    thresholds: RuleThresholds
    rows: tuple[AccountRuleScore, ...]


def _score_row(row: AccountFeatureRow, thresholds: RuleThresholds) -> AccountRuleScore:
    features = row.as_dict()
    delay = features["median_forward_delay_minutes_7d"]
    ratio = features["out_in_ratio_7d"]
    inbound_count = features["in_count_24h"]
    outbound_count = features["out_count_24h"]
    velocity_triggered = None
    if inbound_count is not None and outbound_count is not None:
        velocity_triggered = inbound_count + outbound_count >= thresholds.min_transfer_count_24h

    evaluations = (
        RuleEvaluation(
            rule_id="rapid_forwarding",
            triggered=delay <= thresholds.max_forward_delay_minutes if delay is not None else None,
            features=(("median_forward_delay_minutes_7d", delay),),
        ),
        RuleEvaluation(
            rule_id="high_pass_through",
            triggered=thresholds.min_pass_through_ratio <= ratio <= 1.0 if ratio is not None else None,
            features=(("out_in_ratio_7d", ratio),),
        ),
        RuleEvaluation(
            rule_id="high_velocity",
            triggered=velocity_triggered,
            features=(("in_count_24h", inbound_count), ("out_count_24h", outbound_count)),
        ),
    )
    triggered_count = sum(evaluation.triggered is True for evaluation in evaluations)
    return AccountRuleScore(row.account_id, triggered_count / len(evaluations), evaluations)


def score_rule_baseline(
    batch: AccountFeatureBatch, *, thresholds: RuleThresholds = RuleThresholds()
) -> RuleBaselineBatch:
    """Score the fraction of the three configured rules that triggered.

    A rule outcome of None means a required feature was unavailable. The
    denominator stays fixed so unavailable rules cannot increase a score.
    """
    if batch.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {batch.feature_version!r}")

    return RuleBaselineBatch(
        dataset_id=batch.dataset_id,
        snapshot_id=batch.snapshot_id,
        as_of=batch.as_of,
        currency=batch.currency,
        feature_version=batch.feature_version,
        rule_version=RULE_VERSION,
        thresholds=thresholds,
        rows=tuple(_score_row(row, thresholds) for row in batch.rows),
    )
