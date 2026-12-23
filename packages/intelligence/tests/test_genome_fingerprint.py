import json
from dataclasses import replace
from pathlib import Path

import pytest

from stratum_intelligence.genome.fingerprint import RawFingerprint, describe_fingerprint
from stratum_intelligence.genome.normalization import ReferenceFingerprint, fit_normalizer
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


INPUT = Path(__file__).with_name("fixtures") / "spectra-inputs.json"
LINK = HoldingLink("run-01", "al-01", "al-02", 75)
EARLIER = "2026-01-01T10:05:00Z"
CUTOFF = "2026-01-02T00:00:00Z"
LATER = "2026-01-03T00:00:00Z"

EXPECTED_LAYOUT = (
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


def test_descriptor_order_and_values_are_fixed_with_observed_and_verified_run_data():
    spectra = run_spectra(json.loads(INPUT.read_bytes()), holding_links=[LINK])
    raw = describe_fingerprint(spectra, currency="INR", run_id="run-01")
    assert (raw.ring_id, raw.snapshot_id, raw.as_of) == ("ring-01", "snap-01", EARLIER)
    assert raw.descriptor_version == "genome-1"
    assert tuple(name for name, _ in raw.descriptors) == EXPECTED_LAYOUT
    values = dict(raw.descriptors)
    assert values["account_count"] == 2
    assert values["two_cycle_count"] == 0
    assert values["observed_gross_transfer_minor"] == 190
    assert values["attributed_gross_transfer_minor"] == 150
    assert values["mean_interarrival_seconds"] == values["median_holding_seconds"] == 300
    assert values["rapid_holding_share"] == 1
    assert values["role_pass_through_share"] == values["role_unknown_share"] == 0.5


def test_missing_currency_and_incomplete_run_preserve_missing_values():
    spectra = run_spectra(json.loads(INPUT.read_bytes()), holding_links=[LINK])
    for raw in (
        describe_fingerprint(spectra, currency="INR"),
        describe_fingerprint(spectra, currency="INR", run_id="run-02"),
        describe_fingerprint(spectra, currency="USD", run_id="run-01"),
    ):
        assert tuple(name for name, _ in raw.descriptors) == EXPECTED_LAYOUT
        assert raw.budget_exhausted is {"run-01": False, "run-02": True, None: None}[raw.run_id]
        values = dict(raw.descriptors)
        assert values["two_cycle_count"] == 0
        assert all(
            values[name] is None
            for name in EXPECTED_LAYOUT
            if name.startswith(("role_", "attributed_")) or "holding" in name
        )
        if raw.currency == "USD":
            assert values["observed_gross_transfer_minor"] is None
        else:
            assert values["observed_gross_transfer_minor"] == 190
    with pytest.raises(ValueError, match="unknown AFCE run"):
        describe_fingerprint(spectra, currency="INR", run_id="future")


def test_verified_zero_holding_remains_present_and_missing_evidence_stays_missing():
    payload = json.loads(INPUT.read_bytes())
    historical = describe_fingerprint(run_spectra(payload, holding_links=[LINK]), currency="INR", run_id="run-01")
    normalizer = fit_normalizer([ReferenceFingerprint(historical, EARLIER)], fit_cutoff=CUTOFF)
    payload["snapshot"]["as_of"] = payload["graph"]["as_of"] = LATER
    for field in ("snapshot", "candidate_ring"):
        payload[field]["snapshot_id"] = "later-snap"
    for field in ("results", "requests"):
        for record in payload[field]:
            record["snapshot_id"] = "later-snap"
    payload["transactions"][1]["timestamp"] = payload["transactions"][0]["timestamp"]
    position = EXPECTED_LAYOUT.index("median_holding_seconds")
    for links, expected in [([LINK], 1.0), ([], 0.0)]:
        current = describe_fingerprint(run_spectra(payload, holding_links=links), currency="INR", run_id="run-01")
        normalized = normalizer.transform(current)
        assert normalized.values[position] == (0.0 if links else None)
        assert normalized.vector[position] == 0.0
        assert normalized.vector[len(EXPECTED_LAYOUT) + position] == expected


def _raw(values=(0, -4, None), *, snapshot_id="historical", as_of=EARLIER, currency="INR"):
    return RawFingerprint(
        "ring", snapshot_id, as_of, currency, None, tuple(zip(("zero", "signed", "unfit"), values))
    )


def test_fitted_scale_is_deterministic_and_masks_unsupported_descriptors():
    reference = ReferenceFingerprint(_raw(), CUTOFF)
    other = ReferenceFingerprint(_raw((0, 3, None), snapshot_id="other"), EARLIER)
    normalizer = fit_normalizer([reference, other], fit_cutoff=CUTOFF)
    assert fit_normalizer([other, reference], fit_cutoff=CUTOFF) == normalizer
    assert normalizer.scales == (1.0, 4.0, None)
    target = _raw((0, -8, 7), snapshot_id="target", as_of=CUTOFF)
    result = normalizer.transform(target)
    assert result.values == (0.0, -2.0, None)
    assert result.vector == (0.0, -2.0, 0.0, 1.0, 1.0, 0.0)
    assert result.raw.descriptors[-1] == ("unfit", 7)
    different = fit_normalizer([replace(reference, fingerprint=_raw((0, -8, None)))], fit_cutoff=CUTOFF)
    assert different.descriptor_version != normalizer.descriptor_version


@pytest.mark.parametrize("as_of,available_at,message", [
    (CUTOFF, CUTOFF, "snapshot must precede"),
    (LATER, LATER, "snapshot must precede"),
    (EARLIER, "2026-01-02T00:00:00.0000001Z", "available within the fit window"),
    (EARLIER, "2026-01-01T10:04:59Z", "available within the fit window"),
])
def test_normalization_rejects_later_or_pre_cutoff_evidence(as_of, available_at, message):
    with pytest.raises(ValueError, match=message):
        fit_normalizer([ReferenceFingerprint(_raw(as_of=as_of), available_at)], fit_cutoff=CUTOFF)


def test_normalization_rejects_mismatched_scope_layout_and_nonfinite_values():
    reference = ReferenceFingerprint(_raw(), EARLIER)
    normalizer = fit_normalizer([reference], fit_cutoff=CUTOFF)
    target = _raw(as_of=CUTOFF, snapshot_id="target")
    for incorrect, message in (
        (_raw(as_of=CUTOFF, currency="USD"), "currency differs"),
        (replace(target, descriptor_version="different-version"), "version differs"),
        (replace(target, descriptors=target.descriptors[::-1]), "order differs"),
        (_raw((float("nan"), 1, None), as_of=CUTOFF), "finite numbers"),
        (reference.fingerprint, "precedes normalization fit cutoff"),
    ):
        with pytest.raises(ValueError, match=message):
            normalizer.transform(incorrect)
    with pytest.raises(ValueError, match="duplicate normalization reference"):
        fit_normalizer([reference, reference], fit_cutoff=CUTOFF)
    with pytest.raises(ValueError, match="historical reference"):
        fit_normalizer([], fit_cutoff=CUTOFF)


def test_account_renaming_and_order_leave_projected_descriptors_unchanged():
    payload = json.loads(INPUT.read_bytes())
    expected = describe_fingerprint(run_spectra(payload, holding_links=[LINK]), currency="INR", run_id="run-01")
    names = {"A": "Z", "B": "Y", "C": "X"}
    for part in ("graph", "candidate_ring"):
        payload[part]["account_ids"] = [names[account] for account in reversed(payload[part]["account_ids"])]
    for transfer in payload["transactions"]:
        for key in ("source_account_id", "destination_account_id"):
            transfer[key] = names[transfer[key]]
    for field in ("transactions", "requests", "results", "allocations"):
        payload[field].reverse()
    actual = describe_fingerprint(run_spectra(payload, holding_links=[LINK]), currency="INR", run_id="run-01")
    assert actual == expected
