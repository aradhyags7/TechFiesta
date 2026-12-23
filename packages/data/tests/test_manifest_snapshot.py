"""Unit tests for dataset manifests and immutable point-in-time snapshots."""

from pathlib import Path
import sys
import tempfile
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_data.storage import (
    MANIFEST_VERSION,
    SNAPSHOT_METADATA_VERSION,
    SnapshotExistsError,
    StorageError,
    build_dataset_manifest,
    compute_file_sha256,
    create_point_in_time_snapshot,
    persist_snapshot,
    read_manifest,
    write_manifest,
)
from stratum_data.validation import validate_snapshot


def _tx(tx_id: str, timestamp: str, amount_minor: int = 1000) -> dict:
    return {
        "schema_version": "1.0.0",
        "transaction_id": tx_id,
        "dataset_id": "synthetic-01",
        "source_account_id": "A",
        "destination_account_id": "B",
        "amount_minor": amount_minor,
        "currency": "INR",
        "timestamp": timestamp,
    }


def _manifest(dataset_version: str = "1.0.0", record_count: int = 3) -> object:
    return build_dataset_manifest(
        dataset_id="synthetic-01",
        dataset_version=dataset_version,
        mapping_id="synthetic-01-map",
        mapping_version="1.0.0",
        source_path="contracts/fixtures/minimal/transactions.json",
        source_sha256="D587816795A6AF3F474F2099D9C30EFB8B636D6B21B8480EB87B92A20A1A67C5",
        artifact_path="datasets/processed/synthetic-01.parquet",
        record_count=record_count,
        input_versions={"normalizer": "1.0.0", "validator": "1.0.0"},
    )


class TestManifestAndSnapshots(unittest.TestCase):
    def test_manifest_round_trip_and_file_hash(self) -> None:
        fixture = REPO_ROOT / "contracts" / "fixtures" / "minimal" / "transactions.json"
        digest = compute_file_sha256(fixture)
        self.assertEqual(
            digest,
            "D587816795A6AF3F474F2099D9C30EFB8B636D6B21B8480EB87B92A20A1A67C5",
        )
        manifest = _manifest()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            write_manifest(manifest, path)
            loaded = read_manifest(path)
            self.assertEqual(loaded, manifest)
            self.assertEqual(loaded.manifest_version, MANIFEST_VERSION)
            with self.assertRaises(StorageError):
                write_manifest(manifest, path, overwrite=False)

    def test_cutoff_boundary_and_future_exclusion(self) -> None:
        txs = [
            _tx("TX-01", "2026-01-01T10:00:00Z"),
            _tx("TX-02", "2026-01-01T10:05:00Z"),
            _tx("TX-03", "2026-01-01T10:05:01Z"),
        ]
        pit = create_point_in_time_snapshot(
            txs,
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:05:00Z",
            manifest=_manifest(),
            manifest_path="manifest.json",
        )
        self.assertEqual(
            [t["transaction_id"] for t in pit.transactions],
            ["TX-01", "TX-02"],
        )
        self.assertEqual(pit.metadata.record_count, 2)
        self.assertEqual(pit.metadata.excluded_future_count, 1)
        self.assertEqual(pit.metadata.metadata_version, SNAPSHOT_METADATA_VERSION)
        # Canonical snapshot keeps strictly the 4 domain/snapshot fields.
        self.assertEqual(
            set(pit.snapshot.keys()),
            {"schema_version", "snapshot_id", "graph_id", "as_of"},
        )
        self.assertTrue(validate_snapshot(pit.snapshot).is_valid)

    def test_empty_snapshot(self) -> None:
        txs = [_tx("TX-01", "2026-01-01T12:00:00Z")]
        pit = create_point_in_time_snapshot(
            txs,
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:00:00Z",
            manifest=_manifest(record_count=1),
        )
        self.assertEqual(pit.transactions, ())
        self.assertEqual(pit.metadata.record_count, 0)
        self.assertEqual(pit.metadata.excluded_future_count, 1)
        self.assertTrue(validate_snapshot(pit.snapshot).is_valid)

    def test_deterministic_identity_and_change_sensitivity(self) -> None:
        txs = [_tx("TX-01", "2026-01-01T10:00:00Z")]
        m1 = _manifest(dataset_version="1.0.0", record_count=1)
        m2 = _manifest(dataset_version="1.0.1", record_count=1)

        s1 = create_point_in_time_snapshot(
            txs, graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m1
        )
        s1_repeat = create_point_in_time_snapshot(
            txs, graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m1
        )
        s_diff_cutoff = create_point_in_time_snapshot(
            txs, graph_id="GRAPH-01", as_of="2026-01-01T10:01:00Z", manifest=m1
        )
        s_diff_manifest = create_point_in_time_snapshot(
            txs, graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m2
        )
        s_late_data = create_point_in_time_snapshot(
            [_tx("TX-01", "2026-01-01T10:00:00Z"), _tx("TX-02", "2026-01-01T09:59:00Z")],
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:00:00Z",
            manifest=m2,
        )

        self.assertEqual(s1.snapshot["snapshot_id"], s1_repeat.snapshot["snapshot_id"])
        self.assertNotEqual(s1.snapshot["snapshot_id"], s_diff_cutoff.snapshot["snapshot_id"])
        self.assertNotEqual(s1.snapshot["snapshot_id"], s_diff_manifest.snapshot["snapshot_id"])
        self.assertNotEqual(s1.snapshot["snapshot_id"], s_late_data.snapshot["snapshot_id"])

    def test_snapshot_id_sensitive_to_every_canonical_transaction_field(self) -> None:
        m = _manifest(dataset_version="1.0.0", record_count=1)
        base_tx = _tx("TX-01", "2026-01-01T10:00:00Z", amount_minor=1000)
        base_snap = create_point_in_time_snapshot(
            [base_tx], graph_id="GRAPH-01", as_of="2026-01-01T10:00:00Z", manifest=m
        )
        base_id = base_snap.snapshot["snapshot_id"]

        # Same fields with different dict insertion order produce identical ID.
        reordered_keys_tx = {k: base_tx[k] for k in reversed(list(base_tx.keys()))}
        reordered_snap = create_point_in_time_snapshot(
            [reordered_keys_tx],
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:00:00Z",
            manifest=m,
        )
        self.assertEqual(reordered_snap.snapshot["snapshot_id"], base_id)

        mutations = {
            "source_account_id": "X",
            "destination_account_id": "Y",
            "currency": "USD",
            "channel": "UPI",
            "amount_minor": 1001,
            "timestamp": "2026-01-01T09:59:59Z",
            "transaction_id": "TX-02",
            "dataset_id": "synthetic-02",
        }
        for field, value in mutations.items():
            with self.subTest(field=field):
                mutated = dict(base_tx)
                mutated[field] = value
                mutated_snap = create_point_in_time_snapshot(
                    [mutated],
                    graph_id="GRAPH-01",
                    as_of="2026-01-01T10:00:00Z",
                    manifest=m,
                )
                self.assertNotEqual(mutated_snap.snapshot["snapshot_id"], base_id)

    def test_snapshot_immutability_preserves_previous_snapshot(self) -> None:
        m1 = _manifest(dataset_version="1.0.0", record_count=1)
        m2 = _manifest(dataset_version="1.0.1", record_count=2)
        s1 = create_point_in_time_snapshot(
            [_tx("TX-01", "2026-01-01T10:00:00Z")],
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:05:00Z",
            manifest=m1,
        )
        s2 = create_point_in_time_snapshot(
            [_tx("TX-01", "2026-01-01T10:00:00Z"), _tx("TX-02", "2026-01-01T10:04:00Z")],
            graph_id="GRAPH-01",
            as_of="2026-01-01T10:05:00Z",
            manifest=m2,
        )
        with tempfile.TemporaryDirectory() as tmp:
            dir1 = persist_snapshot(s1, tmp, write_transactions_parquet_file=False)
            with self.assertRaises(SnapshotExistsError):
                persist_snapshot(s1, tmp, write_transactions_parquet_file=False)
            dir2 = persist_snapshot(s2, tmp, write_transactions_parquet_file=False)
            self.assertTrue(dir1.exists())
            self.assertTrue(dir2.exists())
            self.assertNotEqual(dir1, dir2)

    def test_invalid_as_of_timestamp_rejected(self) -> None:
        for bad_as_of in ("2026-01-01T10:00:00+05:30", "2026-01-01T10:00:00", "badZ", ""):
            with self.subTest(as_of=bad_as_of):
                with self.assertRaises(StorageError):
                    create_point_in_time_snapshot(
                        [],
                        graph_id="GRAPH-01",
                        as_of=bad_as_of,
                        manifest=_manifest(record_count=0),
                    )


if __name__ == "__main__":
    unittest.main()
