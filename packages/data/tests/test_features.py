"""Unit tests for leakage-safe feature preparation."""

from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    FeaturePreparationError,
    prepare_account_features,
)
from stratum_data.storage import (
    build_dataset_manifest,
    create_point_in_time_snapshot,
)


def _tx(
    tx_id: str,
    src: str,
    dst: str,
    amount_minor: int,
    timestamp: str,
    dataset_id: str = "synthetic-01",
) -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": dataset_id,
        "source_account_id": src,
        "destination_account_id": dst,
        "amount_minor": amount_minor,
        "currency": "INR",
        "timestamp": timestamp,
    }


def _manifest(dataset_id: str = "synthetic-01", dataset_version: str = "1.0.0") -> object:
    return build_dataset_manifest(
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        mapping_id="synthetic-01-map",
        mapping_version="1.0.0",
        source_path="contracts/fixtures/minimal/transactions.json",
        source_sha256="D587816795A6AF3F474F2099D9C30EFB8B636D6B21B8480EB87B92A20A1A67C5",
        artifact_path="datasets/processed/synthetic-01.parquet",
        record_count=2,
        input_versions={"normalizer": "1.0.0"},
    )


class TestFeaturePreparation(unittest.TestCase):
    def test_deterministic_features_and_provenance(self) -> None:
        m = _manifest()
        txs = [
            _tx("TX-01", "A", "B", 1000, "2026-01-01T10:00:00Z"),
            _tx("TX-02", "B", "C", 900, "2026-01-01T10:05:00Z"),
        ]
        snap = create_point_in_time_snapshot(
            txs, graph_id="GRAPH-01", as_of="2026-01-01T10:05:00Z", manifest=m
        )
        res = prepare_account_features(snap, m, as_of="2026-01-01T10:05:00Z")

        self.assertEqual([f["account_id"] for f in res.features], ["A", "B", "C"])
        # Strict ml/features contract envelope — no extra fields.
        for rec in res.features:
            self.assertEqual(
                set(rec.keys()),
                {"schema_version", "account_id", "as_of", "values"},
            )
            self.assertEqual(rec["schema_version"], FEATURE_SCHEMA_VERSION)
            self.assertEqual(len(rec["values"]), len(FEATURE_NAMES))

        # Account B: 1 in (1000 from A), 1 out (900 to C).
        self.assertEqual(res.features[1]["values"], [1, 1, 1000, 900, 1, 1])

        prov = res.provenance
        self.assertEqual(prov.dataset_id, "synthetic-01")
        self.assertEqual(prov.dataset_version, "1.0.0")
        self.assertEqual(prov.mapping_version, "1.0.0")
        self.assertEqual(prov.snapshot_id, snap.snapshot["snapshot_id"])
        self.assertEqual(prov.as_of, "2026-01-01T10:05:00Z")
        self.assertEqual(prov.manifest_sha256, m.content_sha256())
        self.assertEqual(prov.feature_names, FEATURE_NAMES)
        self.assertEqual(prov.transaction_count, 2)
        self.assertEqual(prov.account_count, 3)

    def test_cutoff_after_decision_time_rejected(self) -> None:
        m = _manifest()
        snap = create_point_in_time_snapshot(
            [], graph_id="GRAPH-01", as_of="2026-01-01T10:05:00Z", manifest=m
        )
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(
                snap,
                m,
                as_of="2026-01-01T10:05:00Z",
                decision_time="2026-01-01T10:00:00Z",
            )

    def test_future_dated_transaction_rejected(self) -> None:
        m = _manifest()
        snap = create_point_in_time_snapshot(
            [], graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m
        )
        future_tx = _tx("TX-99", "A", "B", 500, "2026-01-01T10:00:01Z")
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(
                snap,
                m,
                as_of="2026-01-01T10:00:00Z",
                transactions_override=[future_tx],
            )

    def test_label_leakage_rejected(self) -> None:
        m = _manifest()
        snap = create_point_in_time_snapshot(
            [], graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m
        )
        labeled_tx = _tx("TX-01", "A", "B", 500, "2026-01-01T09:59:00Z")
        labeled_tx["is_mule"] = 1
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(
                snap,
                m,
                as_of="2026-01-01T10:00:00Z",
                transactions_override=[labeled_tx],
            )

    def test_mismatched_manifest_dataset_and_cutoff_rejected(self) -> None:
        m1 = _manifest(dataset_id="synthetic-01", dataset_version="1.0.0")
        m_other_ds = _manifest(dataset_id="synthetic-02", dataset_version="1.0.0")
        snap = create_point_in_time_snapshot(
            [], graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m1
        )
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(snap, m_other_ds, as_of="2026-01-01T10:00:00Z")
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(snap, m1, as_of="2026-01-01T10:05:00Z")

        # Transaction with wrong dataset_id rejected.
        wrong_tx = _tx(
            "TX-01", "A", "B", 500, "2026-01-01T09:59:00Z", dataset_id="other"
        )
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(
                snap,
                m1,
                as_of="2026-01-01T10:00:00Z",
                transactions_override=[wrong_tx],
            )

    def test_invalid_as_of_timestamp_rejected(self) -> None:
        m = _manifest()
        snap = create_point_in_time_snapshot(
            [], graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m
        )
        with self.assertRaises(FeaturePreparationError):
            prepare_account_features(snap, m, as_of="2026-01-01T10:00:00+05:30")

    def test_mixed_currency_input_rejected_without_cross_currency_sum(self) -> None:
        m = _manifest()
        tx_inr = _tx("TX-01", "A", "B", 1000, "2026-01-01T10:00:00Z")
        tx_usd = _tx("TX-02", "A", "B", 500, "2026-01-01T10:01:00Z")
        tx_usd["currency"] = "USD"

        snap = create_point_in_time_snapshot(
            [tx_inr, tx_usd],
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:05:00Z",
            manifest=m,
        )
        with self.assertRaises(FeaturePreparationError) as ctx:
            prepare_account_features(snap, m, as_of="2026-01-01T10:05:00Z")
        self.assertIn("Mixed currencies", str(ctx.exception))
        self.assertIn("INR", str(ctx.exception))
        self.assertIn("USD", str(ctx.exception))

    def test_single_currency_preserves_exact_integer_minor_units(self) -> None:
        m = _manifest()
        tx1 = _tx("TX-01", "A", "B", 1000, "2026-01-01T10:00:00Z")
        tx1["currency"] = "USD"
        tx2 = _tx("TX-02", "A", "B", 250, "2026-01-01T10:01:00Z")
        tx2["currency"] = "USD"

        snap = create_point_in_time_snapshot(
            [tx1, tx2],
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:05:00Z",
            manifest=m,
        )
        res = prepare_account_features(snap, m, as_of="2026-01-01T10:05:00Z")
        # Account B: incoming_amount_minor = 1250 (exact int).
        b_values = res.features[1]["values"]
        self.assertEqual(b_values[2], 1250)
        self.assertIs(type(b_values[2]), int)


if __name__ == "__main__":
    unittest.main()
