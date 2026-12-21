"""Assemble a fixed layout of Genome descriptors for a selected scope."""

import re
from dataclasses import asdict, dataclass

from ..spectra.pipeline import SpectraResult
from .behavior import CounterpartyBehavior, compute_behavioral_descriptors
from .descriptors import compute_structural_descriptors
from .financial import CurrencyFinancialDescriptors, compute_financial_descriptors
from .motifs import compute_motif_descriptors
from .timing import compute_timing_descriptors


DESCRIPTOR_VERSION = "genome-1"
DESCRIPTOR_NAMES = (
    "account_count", "directed_edge_count", "density", "max_in_degree", "max_out_degree",
    "source_share", "sink_share", "isolated_share", "branching_in_share", "branching_out_share",
    "layer_count", "fan_in_count", "fan_out_count", "two_hop_chain_count", "three_hop_chain_count",
    "two_cycle_count", "three_cycle_count", "four_cycle_count", "split_rejoin_count",
    "observed_gross_transfer_minor", "observed_internal_transfer_share",
    "observed_boundary_retention_ratio", "observed_boundary_balance_ratio",
    "observed_incoming_concentration", "observed_outgoing_concentration",
    "attributed_gross_transfer_minor", "attributed_internal_transfer_share",
    "attributed_boundary_retention_ratio", "attributed_boundary_balance_ratio",
    "attributed_incoming_concentration", "attributed_outgoing_concentration",
    "activity_span_seconds", "mean_interarrival_seconds", "median_interarrival_seconds",
    "interarrival_stddev_seconds", "burstiness", "mean_holding_seconds", "median_holding_seconds",
    "rapid_holding_share", "observed_repeated_pair_share", "observed_repeated_transaction_share",
    "observed_reciprocal_pair_share", "observed_external_counterparty_count",
    "attributed_repeated_pair_share", "attributed_repeated_transaction_share",
    "attributed_reciprocal_pair_share", "attributed_external_counterparty_count",
    "role_collector_share", "role_distributor_share", "role_pass_through_share",
    "role_consolidator_share", "role_exit_share", "role_coordinator_share", "role_bystander_share",
    "role_unknown_share",
)
ROLE_ORDER = (
    "collector", "distributor", "pass_through", "consolidator", "exit", "coordinator",
    "bystander", "unknown",
)
DescriptorValue = int | float | None


@dataclass(frozen=True)
class RawFingerprint:
    ring_id: str
    snapshot_id: str
    as_of: str
    currency: str
    run_id: str | None
    descriptors: tuple[tuple[str, DescriptorValue], ...]
    descriptor_version: str = DESCRIPTOR_VERSION
    budget_exhausted: bool | None = None


def _financial_values(row: CurrencyFinancialDescriptors | None) -> dict[str, DescriptorValue]:
    gross = row.gross_transfer_minor if row else None
    return {
        "gross_transfer_minor": gross,
        "internal_transfer_share": row.internal_minor / gross if row and gross else None,
        "boundary_retention_ratio": row.boundary.retention_ratio if row else None,
        "boundary_balance_ratio": row.boundary_balance_ratio if row else None,
        "incoming_concentration": row.incoming.herfindahl_index if row else None,
        "outgoing_concentration": row.outgoing.herfindahl_index if row else None,
    }


def _behavioral_values(row: CounterpartyBehavior | None) -> dict[str, DescriptorValue]:
    return {
        "repeated_pair_share": row.repeated_pair_share if row else None,
        "repeated_transaction_share": row.repeated_transaction_share if row else None,
        "reciprocal_pair_share": row.reciprocal_pair_share if row else None,
        "external_counterparty_count": row.external_counterparty_count if row else None,
    }


def describe_fingerprint(
    spectra: SpectraResult, *, currency: str, run_id: str | None = None
) -> RawFingerprint:
    """Project the ring into the v1 Genome layout with missing values intact."""
    if re.fullmatch(r"[A-Z]{3}", currency) is None:
        raise ValueError("currency must be a three-letter uppercase code")
    inputs = spectra.inputs
    runs = {run.run_id: run for run in inputs.hypotheses}
    if run_id is not None and run_id not in runs:
        raise ValueError(f"unknown AFCE run: {run_id}")
    selected = runs.get(run_id) if run_id is not None else None

    structure = compute_structural_descriptors(inputs)
    motifs = compute_motif_descriptors(inputs)
    financial = compute_financial_descriptors(inputs)
    timing = compute_timing_descriptors(spectra)
    behavior = compute_behavioral_descriptors(spectra)
    observed_money = next((row for row in financial.observed if row.currency == currency), None)
    observed_timing = next((row for row in timing.observed if row.currency == currency), None)
    observed_behavior = next((row for row in behavior.observed if row.currency == currency), None)
    attributed_money = None
    attributed_behavior = None
    holding = None
    role_shares: dict[str, float | None] = {}
    if selected is not None and not selected.budget_exhausted:
        run_money = next(row for row in financial.runs if row.hypothesis.run_id == run_id)
        run_timing = next(row for row in timing.runs if row.hypothesis.run_id == run_id)
        run_behavior = next(row for row in behavior.runs if row.hypothesis.run_id == run_id)
        attributed_money = next((row for row in run_money.by_currency if row.currency == currency), None)
        attributed_behavior = next((row for row in run_behavior.counterparties if row.currency == currency), None)
        holding = next((row for row in run_timing.holding_by_currency if row.currency == currency), None)
        role_mix = next((row for row in run_behavior.role_mix if row.currency == currency), None)
        if role_mix is not None:
            role_shares = {share.role: share.proportion for share in role_mix.roles}

    n = structure.account_count
    values: dict[str, DescriptorValue] = {
        "account_count": n,
        "directed_edge_count": structure.directed_edge_count,
        "density": structure.density,
        "max_in_degree": len(structure.in_degree_histogram) - 1 if n else None,
        "max_out_degree": len(structure.out_degree_histogram) - 1 if n else None,
        "source_share": structure.source_count / n if n else None,
        "sink_share": structure.sink_count / n if n else None,
        "isolated_share": structure.isolated_count / n if n else None,
        "branching_in_share": structure.branching_in_count / n if n else None,
        "branching_out_share": structure.branching_out_count / n if n else None,
        "layer_count": structure.layer_count,
        **asdict(motifs),
        **{f"observed_{name}": value for name, value in _financial_values(observed_money).items()},
        **{f"attributed_{name}": value for name, value in _financial_values(attributed_money).items()},
        "activity_span_seconds": observed_timing.activity_span_seconds if observed_timing else None,
        "mean_interarrival_seconds": observed_timing.mean_interarrival_seconds if observed_timing else None,
        "median_interarrival_seconds": observed_timing.median_interarrival_seconds if observed_timing else None,
        "interarrival_stddev_seconds": observed_timing.interarrival_stddev_seconds if observed_timing else None,
        "burstiness": observed_timing.burstiness if observed_timing else None,
        "mean_holding_seconds": holding.timing.mean_seconds if holding else None,
        "median_holding_seconds": holding.timing.median_seconds if holding else None,
        "rapid_holding_share": holding.rapid_matched_share if holding else None,
        **{f"observed_{name}": value for name, value in _behavioral_values(observed_behavior).items()},
        **{f"attributed_{name}": value for name, value in _behavioral_values(attributed_behavior).items()},
        **{f"role_{role}_share": role_shares.get(role) for role in ROLE_ORDER},
    }
    return RawFingerprint(
        ring_id=inputs.ring_id,
        snapshot_id=inputs.snapshot_id,
        as_of=inputs.as_of,
        currency=currency,
        run_id=run_id,
        descriptors=tuple((name, values[name]) for name in DESCRIPTOR_NAMES),
        budget_exhausted=selected.budget_exhausted if selected is not None else None,
    )
