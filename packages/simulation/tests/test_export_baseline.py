import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError


TESTS_DIR = Path(__file__).resolve().parent
CONTRACTS_DIR = TESTS_DIR.parents[2] / "contracts"
BASELINE_FIXTURE = TESTS_DIR / "fixtures" / "baseline.transactions.json"


@pytest.fixture
def transaction_validator():
    schema_path = CONTRACTS_DIR / "schemas/v1/domain/transaction.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return Draft202012Validator(
        schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def test_export_matches_fixture_and_validates_against_v1(tmp_path, transaction_validator):
    output = tmp_path / "transactions.json"

    subprocess.run(
        [sys.executable, "-B", "-m", "stratum_simulation.export_baseline", str(output)],
        check=True,
    )

    expected = BASELINE_FIXTURE.read_text(encoding="utf-8")
    assert output.read_bytes() == expected.encode("utf-8")
    transactions = json.loads(output.read_text(encoding="utf-8"))
    assert len(transactions) == 12
    for transaction in transactions:
        transaction_validator.validate(transaction)


def test_validator_rejects_invalid_transaction_and_timestamp(transaction_validator):
    invalid_path = CONTRACTS_DIR / "examples/invalid/transaction.json"
    invalid = json.loads(invalid_path.read_text(encoding="utf-8"))
    with pytest.raises(ValidationError, match="less than the minimum"):
        transaction_validator.validate(invalid)

    transaction = json.loads(BASELINE_FIXTURE.read_text(encoding="utf-8"))[0]
    transaction["timestamp"] = "2026-02-30T00:00:00Z"
    with pytest.raises(ValidationError, match="date-time"):
        transaction_validator.validate(transaction)
