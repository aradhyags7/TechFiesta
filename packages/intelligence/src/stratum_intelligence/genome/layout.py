"""Canonical ordered Genome descriptor names, units and raw bounds."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DescriptorSpec:
    name: str
    unit: str
    minimum: int | None = 0
    maximum: int | None = None


DESCRIPTOR_VERSION = "genome-1"
DESCRIPTORS = (
    DescriptorSpec("account_count", "count"),
    DescriptorSpec("directed_edge_count", "count"),
    DescriptorSpec("density", "ratio", maximum=1),
    DescriptorSpec("max_in_degree", "count"),
    DescriptorSpec("max_out_degree", "count"),
    DescriptorSpec("source_share", "ratio", maximum=1),
    DescriptorSpec("sink_share", "ratio", maximum=1),
    DescriptorSpec("isolated_share", "ratio", maximum=1),
    DescriptorSpec("branching_in_share", "ratio", maximum=1),
    DescriptorSpec("branching_out_share", "ratio", maximum=1),
    DescriptorSpec("layer_count", "count"),
    DescriptorSpec("fan_in_count", "count"),
    DescriptorSpec("fan_out_count", "count"),
    DescriptorSpec("two_hop_chain_count", "count"),
    DescriptorSpec("three_hop_chain_count", "count"),
    DescriptorSpec("two_cycle_count", "count"),
    DescriptorSpec("three_cycle_count", "count"),
    DescriptorSpec("four_cycle_count", "count"),
    DescriptorSpec("split_rejoin_count", "count"),
    DescriptorSpec("observed_gross_transfer_minor", "minor_units"),
    DescriptorSpec("observed_internal_transfer_share", "ratio", maximum=1),
    DescriptorSpec("observed_boundary_retention_ratio", "ratio", minimum=None, maximum=1),
    DescriptorSpec("observed_boundary_balance_ratio", "ratio", maximum=1),
    DescriptorSpec("observed_incoming_concentration", "ratio", maximum=1),
    DescriptorSpec("observed_outgoing_concentration", "ratio", maximum=1),
    DescriptorSpec("attributed_gross_transfer_minor", "minor_units"),
    DescriptorSpec("attributed_internal_transfer_share", "ratio", maximum=1),
    DescriptorSpec("attributed_boundary_retention_ratio", "ratio", minimum=None, maximum=1),
    DescriptorSpec("attributed_boundary_balance_ratio", "ratio", maximum=1),
    DescriptorSpec("attributed_incoming_concentration", "ratio", maximum=1),
    DescriptorSpec("attributed_outgoing_concentration", "ratio", maximum=1),
    DescriptorSpec("activity_span_seconds", "seconds"),
    DescriptorSpec("mean_interarrival_seconds", "seconds"),
    DescriptorSpec("median_interarrival_seconds", "seconds"),
    DescriptorSpec("interarrival_stddev_seconds", "seconds"),
    DescriptorSpec("burstiness", "ratio", minimum=-1, maximum=1),
    DescriptorSpec("mean_holding_seconds", "seconds"),
    DescriptorSpec("median_holding_seconds", "seconds"),
    DescriptorSpec("rapid_holding_share", "ratio", maximum=1),
    DescriptorSpec("observed_repeated_pair_share", "ratio", maximum=1),
    DescriptorSpec("observed_repeated_transaction_share", "ratio", maximum=1),
    DescriptorSpec("observed_reciprocal_pair_share", "ratio", maximum=1),
    DescriptorSpec("observed_external_counterparty_count", "count"),
    DescriptorSpec("attributed_repeated_pair_share", "ratio", maximum=1),
    DescriptorSpec("attributed_repeated_transaction_share", "ratio", maximum=1),
    DescriptorSpec("attributed_reciprocal_pair_share", "ratio", maximum=1),
    DescriptorSpec("attributed_external_counterparty_count", "count"),
    DescriptorSpec("role_collector_share", "ratio", maximum=1),
    DescriptorSpec("role_distributor_share", "ratio", maximum=1),
    DescriptorSpec("role_pass_through_share", "ratio", maximum=1),
    DescriptorSpec("role_consolidator_share", "ratio", maximum=1),
    DescriptorSpec("role_exit_share", "ratio", maximum=1),
    DescriptorSpec("role_coordinator_share", "ratio", maximum=1),
    DescriptorSpec("role_bystander_share", "ratio", maximum=1),
    DescriptorSpec("role_unknown_share", "ratio", maximum=1),
)
DESCRIPTOR_NAMES = tuple(descriptor.name for descriptor in DESCRIPTORS)
