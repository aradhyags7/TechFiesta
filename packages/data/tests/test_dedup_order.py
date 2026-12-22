"""Unit tests for transaction deduplication and deterministic ordering."""

from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.preprocessing import deduplicate_and_order_transactions


def _tx(
    tx_id: str,
    timestamp: str = "2026-01-01T10:00:00Z",
    dataset_id: str = "synthetic-01",
    amount_minor: int = 1000,
) -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": dataset_id,
        "source_account_id": "A",
        "destination_account_id": "B",
        "amount_minor": amount_minor,
        "currency": "INR",
        "timestamp": timestamp,
    }


class TestDeduplicationAndOrdering(unittest.TestCase):
    def test_empty_input(self) -> None:
        result = deduplicate_and_order_transactions([])
        self.assertEqual(result.ordered_records, [])
        self.assertEqual(result.tracked_records, ())
        self.assertEqual(result.duplicates, ())
        self.assertEqual(result.conflicts, ())
        self.assertEqual(result.ambiguous_timestamp_groups, {})
        self.assertEqual(result.input_count, 0)
        self.assertEqual(result.retained_count, 0)
        self.assertEqual(result.duplicate_count, 0)
        self.assertEqual(result.conflict_record_count, 0)

    def test_exact_duplicates_retain_first_and_report_subsequent(self) -> None:
        rec1 = _tx("TX-01", "2026-01-01T10:00:00Z")
        rec2 = _tx("TX-01", "2026-01-01T10:00:00Z")
        rec3 = _tx("TX-02", "2026-01-01T10:05:00Z")

        result = deduplicate_and_order_transactions([rec1, rec2, rec3])
        self.assertEqual(result.input_count, 3)
        self.assertEqual(result.retained_count, 2)
        self.assertEqual(result.duplicate_count, 1)
        self.assertEqual(result.conflict_record_count, 0)
        self.assertEqual(
            [t.index for t in result.tracked_records],
            [0, 2],
        )
        self.assertEqual(len(result.duplicates), 1)
        dup = result.duplicates[0]
        self.assertEqual(dup.key, ("synthetic-01", "TX-01"))
        self.assertEqual(dup.retained_index, 0)
        self.assertEqual(dup.duplicate_index, 1)
        self.assertEqual(dup.record, rec2)

    def test_conflicting_duplicates_quarantine_all_occurrences(self) -> None:
        rec1 = _tx("TX-01", "2026-01-01T10:00:00Z", amount_minor=1000)
        rec2 = _tx("TX-01", "2026-01-01T10:00:00Z", amount_minor=2000)
        rec3 = _tx("TX-02", "2026-01-01T10:05:00Z", amount_minor=500)

        result = deduplicate_and_order_transactions([rec1, rec2, rec3])
        self.assertEqual(result.input_count, 3)
        self.assertEqual(result.retained_count, 1)
        self.assertEqual(result.duplicate_count, 0)
        self.assertEqual(result.conflict_record_count, 2)
        self.assertEqual(
            [r["transaction_id"] for r in result.ordered_records],
            ["TX-02"],
        )
        self.assertEqual(len(result.conflicts), 1)
        conflict = result.conflicts[0]
        self.assertEqual(conflict.key, ("synthetic-01", "TX-01"))
        self.assertEqual(conflict.indexes, (0, 1))
        self.assertEqual(conflict.records, (rec1, rec2))

    def test_same_transaction_id_different_dataset_ids_both_retained(self) -> None:
        rec1 = _tx("TX-01", "2026-01-01T10:00:00Z", dataset_id="ds-a")
        rec2 = _tx("TX-01", "2026-01-01T10:01:00Z", dataset_id="ds-b")

        result = deduplicate_and_order_transactions([rec1, rec2])
        self.assertEqual(result.retained_count, 2)
        self.assertEqual(result.duplicate_count, 0)
        self.assertEqual(result.conflict_record_count, 0)
        self.assertEqual(
            [r["dataset_id"] for r in result.ordered_records],
            ["ds-a", "ds-b"],
        )

    def test_chronological_ordering_including_fractional_seconds(self) -> None:
        rec_late = _tx("TX-03", "2026-01-01T10:00:01Z")
        rec_mid = _tx("TX-02", "2026-01-01T10:00:00.500000Z")
        rec_early = _tx("TX-01", "2026-01-01T10:00:00Z")

        result = deduplicate_and_order_transactions([rec_late, rec_mid, rec_early])
        self.assertEqual(
            [r["transaction_id"] for r in result.ordered_records],
            ["TX-01", "TX-02", "TX-03"],
        )
        self.assertEqual(
            [t.index for t in result.tracked_records],
            [2, 1, 0],
        )
        self.assertEqual(result.ambiguous_timestamp_groups, {})
        self.assertTrue(all(not t.is_ambiguous_timestamp for t in result.tracked_records))

    def test_tied_timestamps_preserve_source_order_and_flag_ambiguous(self) -> None:
        rec1 = _tx("TX-A", "2026-01-01T10:00:00Z")
        rec2 = _tx("TX-B", "2026-01-01T10:00:00.000000Z")
        rec3 = _tx("TX-C", "2026-01-01T10:05:00Z")

        result = deduplicate_and_order_transactions([rec1, rec2, rec3])
        self.assertEqual(
            [r["transaction_id"] for r in result.ordered_records],
            ["TX-A", "TX-B", "TX-C"],
        )
        self.assertEqual(
            [t.is_ambiguous_timestamp for t in result.tracked_records],
            [True, True, False],
        )
        self.assertEqual(
            result.ambiguous_timestamp_groups,
            {"2026-01-01T10:00:00Z": (0, 1)},
        )
        # No extra fields added to canonical records.
        self.assertEqual(set(result.ordered_records[0].keys()), set(rec1.keys()))


if __name__ == "__main__":
    unittest.main()
