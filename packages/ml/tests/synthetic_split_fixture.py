import json
from pathlib import Path

from stratum_ml.features import build_account_features
from stratum_ml.graphs.snapshot import build_transaction_snapshot
from stratum_ml.training.split import AccountLabel, SplitBoundaries


FIXTURES = Path(__file__).with_name("fixtures")


def load_snapshot_fixture():
    fixture = json.loads((FIXTURES / "chronological_split.json").read_text(encoding="utf-8"))
    snapshots = [
        build_transaction_snapshot(fixture["transactions"], dataset_id=fixture["dataset_id"], **snapshot)
        for snapshot in fixture["snapshots"]
    ]
    batches = [build_account_features(snapshot, currency=fixture["currency"]) for snapshot in snapshots]
    return snapshots, batches, SplitBoundaries(**fixture["boundaries"])


def load_label_fixture():
    label_records = json.loads((FIXTURES / "chronological_labels.json").read_text(encoding="utf-8"))
    return [AccountLabel(**record) for record in label_records]


def load_chronological_fixture():
    _, batches, boundaries = load_snapshot_fixture()
    return batches, load_label_fixture(), boundaries
