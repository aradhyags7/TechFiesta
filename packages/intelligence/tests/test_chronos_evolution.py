from dataclasses import replace
from datetime import date

import pytest

from stratum_intelligence.chronos.evolution import compute_evolution, snapshot_metrics
from stratum_intelligence.chronos.snapshots import daily_snapshot_records, prepare_snapshots


def _transaction(number, day, source, target, amount, currency="INR"):
    return {
        "schema_version": "1.0.0",
        "dataset_id": "synthetic-evolution",
        "transaction_id": f"tx-{number:02d}",
        "source_account_id": source,
        "destination_account_id": target,
        "amount_minor": amount,
        "currency": currency,
        "timestamp": f"2026-01-{day:02d}T12:00:00Z",
    }


@pytest.fixture
def history():
    transactions = [
        _transaction(1, 1, "A", "B", 100),
        _transaction(2, 1, "A", "B", 30),
        _transaction(3, 1, "B", "C", 70, "USD"),
        _transaction(4, 1, "S", "S", 5),
        _transaction(5, 2, "A", "B", 60),
        _transaction(6, 2, "B", "D", 40),
        _transaction(7, 2, "D", "A", 3),
        _transaction(8, 2, "D", "E", 8, "EUR"),
        _transaction(9, 3, "C", "F", 10, "USD"),
        _transaction(10, 3, "F", "G", 20, "USD"),
    ]
    records = daily_snapshot_records(date(2026, 1, 2), date(2026, 1, 5), prefix="evolution")
    return transactions, records


def test_observed_value_counts_payments_and_density_counts_unique_directed_edges(history):
    transactions, records = history
    snapshot, = prepare_snapshots(transactions, records[:1], window_days=1)
    metrics = snapshot_metrics(snapshot)

    assert metrics.snapshot == snapshot
    assert metrics.account_ids == ("A", "B", "C", "S")
    assert metrics.account_count == 4
    assert metrics.transaction_count == 4
    assert metrics.value_by_currency_minor == {"INR": 135, "USD": 70}
    assert metrics.directed_edge_count == 2
    assert metrics.density == pytest.approx(2 / 12)
    assert metrics.layer_count == 3


def test_adjacent_changes_keep_account_history_and_signed_currency_deltas(history):
    transactions, records = history
    windows = prepare_snapshots(transactions, records, window_days=1)
    evolution = compute_evolution(reversed(windows))

    assert tuple(metrics.snapshot for metrics in evolution.snapshots) == windows
    first, second, third = evolution.changes
    assert first.previous == evolution.snapshots[0]
    assert first.current == evolution.snapshots[1]
    assert first.new_accounts == ("D", "E")
    assert first.reactivated_accounts == ()
    assert first.inactive_accounts == ("C", "S")
    assert first.account_count_change == first.transaction_count_change == 0
    assert first.value_change_by_currency_minor == {"EUR": 8, "INR": -32, "USD": -70}
    assert first.density_change == pytest.approx(2 / 12)
    assert first.layer_count_change == -1
    assert second.new_accounts == ("F", "G")
    assert second.reactivated_accounts == ("C",)
    assert second.inactive_accounts == ("A", "B", "D", "E")
    assert second.account_count_change == -1
    assert second.transaction_count_change == -2
    assert second.value_change_by_currency_minor == {"EUR": -8, "INR": -103, "USD": 30}
    assert third.inactive_accounts == ("C", "F", "G")
    assert third.value_change_by_currency_minor == {"USD": -30}
    assert third.current.account_count == third.current.transaction_count == 0
    assert third.current.density == third.current.layer_count == 0


def test_layers_follow_longest_chain_of_components_with_cycles_and_shortcuts(history):
    _, records = history
    edges = (
        ("A", "B"), ("B", "A"), ("B", "C"), ("C", "D"), ("D", "C"),
        ("D", "E"), ("A", "E"), ("Z", "Z"),
    )
    transactions = [
        _transaction(number, 1, source, target, 1)
        for number, (source, target) in enumerate(edges, 1)
    ]
    snapshot, = prepare_snapshots(reversed(transactions), records[:1], window_days=1)
    metrics = snapshot_metrics(snapshot)
    assert metrics.layer_count == 3
    assert metrics.directed_edge_count == 7
    assert metrics.density == pytest.approx(7 / 30)

    self_only, = prepare_snapshots(transactions[-1:], records[:1], window_days=1)
    metrics = snapshot_metrics(self_only)
    assert metrics.account_count == metrics.layer_count == 1
    assert metrics.density == 0


def test_future_transactions_and_windows_leave_earlier_evolution_unchanged(history):
    transactions, records = history
    prefix = compute_evolution(prepare_snapshots(transactions[:8], records[:2], window_days=1))
    full = compute_evolution(prepare_snapshots(transactions, records, window_days=1))
    assert prefix.snapshots == full.snapshots[:2]
    assert prefix.changes == full.changes[:1]


def test_empty_series_and_ambiguous_snapshot_order(history):
    transactions, records = history
    first, second = prepare_snapshots(transactions, records[:2], window_days=1)
    assert compute_evolution([]).snapshots == ()
    assert compute_evolution([first]).changes == ()
    with pytest.raises(ValueError, match="duplicate snapshot ID"):
        compute_evolution([first, replace(second, snapshot_id=first.snapshot_id)])
    with pytest.raises(ValueError, match="share the same cutoff"):
        compute_evolution([first, replace(second, as_of=first.as_of)])
