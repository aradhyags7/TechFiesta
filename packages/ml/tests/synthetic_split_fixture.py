import json
from pathlib import Path

from stratum_ml.features import build_account_features
from stratum_ml.graphs.snapshot import build_transaction_snapshot
from stratum_ml.training.split import AccountLabel, SplitBoundaries


FIXTURES = Path(__file__).with_name("fixtures")


def load_chronological_fixture():
    fixture = json.loads((FIXTURES / "chronological_split.json").read_text(encoding="utf-8"))
    label_records = json.loads((FIXTURES / "chronological_labels.json").read_text(encoding="utf-8"))
    batches = [
        build_account_features(
            build_transaction_snapshot(fixture["transactions"], dataset_id=fixture["dataset_id"], **snapshot),
            currency=fixture["currency"],
        )
        for snapshot in fixture["snapshots"]
    ]
    labels = [AccountLabel(**record) for record in label_records]
    return batches, labels, SplitBoundaries(**fixture["boundaries"])
