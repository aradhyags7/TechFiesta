"""Produce v1 Aegis review records from a synthetic Spectra fixture."""

import argparse
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from jsonschema import ValidationError

from ..spectra.inputs import Record, SpectraInputs, _timestamp_key
from ..spectra.pipeline import SpectraResult, _validator, run_spectra
from .assessment import Assessment, assess_accounts


def _validate_evidence_refs(
    inputs: SpectraInputs, references: set[tuple[str, str]], evidence: Iterable[Record],
) -> None:
    if not references:
        return

    validate = _validator("investigation/evidence").validate
    evidence_by_id = {}
    for record in evidence:
        validate(record)
        evidence_id = record["evidence_id"]
        if evidence_id in evidence_by_id:
            raise ValueError(f"duplicate evidence ID: {evidence_id}")
        evidence_by_id[evidence_id] = record

    cutoff = _timestamp_key(inputs.as_of)
    transfers = {transfer.transaction_id: transfer for transfer in inputs.observed_transfers}
    for run_id, evidence_id in sorted(references):
        record = evidence_by_id.get(evidence_id)
        if record is None:
            raise ValueError(f"missing evidence {evidence_id} for AFCE run {run_id}")
        if record["run_id"] != run_id:
            raise ValueError(f"evidence {evidence_id} belongs to AFCE run {record['run_id']}, expected {run_id}")
        observed_at = _timestamp_key(record["observed_at"])
        if observed_at > cutoff:
            raise ValueError(f"evidence {evidence_id} is after the selected snapshot cutoff")
        for transaction_id in record["transaction_ids"]:
            transfer = transfers.get(transaction_id)
            if transfer is None:
                raise ValueError(f"evidence {evidence_id} references a transaction outside the selected graph")
            if observed_at < _timestamp_key(transfer.timestamp):
                raise ValueError(f"evidence {evidence_id} predates transaction {transaction_id}")


@dataclass(frozen=True)
class AegisResult:
    """Keep the snapshot, hypotheses and review explanations alongside v1 output."""

    spectra: SpectraResult
    assessments: tuple[Assessment, ...]

    def bystander_assessments(self, *, evidence: Iterable[Record] = ()) -> list[dict[str, object]]:
        """Validate the records and resolve their evidence before exporting the batch."""
        validator = _validator("intelligence/bystander-assessment")
        records = []
        references = set()
        for assessment in self.assessments:
            exposure = assessment.exposure
            record = {
                "schema_version": "1.0.0",
                "account_id": exposure.account_id,
                "run_id": exposure.run_id,
                "evidence_ids": list(exposure.evidence_ids),
                "exposure_minor": exposure.exposure_minor,
                "currency": exposure.currency,
                "review_required": assessment.review_required,
            }
            validator.validate(record)
            references.update((exposure.run_id, evidence_id) for evidence_id in exposure.evidence_ids)
            records.append(record)
        _validate_evidence_refs(self.spectra.inputs, references, evidence)
        return records

    def review_handoff(self, *, evidence: Iterable[Record] = ()) -> dict[str, list[dict[str, object]]]:
        """Export validated assessments with their run-scoped explanations."""
        records = self.bystander_assessments(evidence=evidence)
        explanations = []
        for assessment in self.assessments:
            exposure = assessment.exposure
            explanations.append({
                "account_id": exposure.account_id,
                "run_id": exposure.run_id,
                "currency": exposure.currency,
                "snapshot_id": exposure.snapshot_id,
                "ring_id": exposure.ring_id,
                "as_of": assessment.as_of,
                "outlook": assessment.outlook,
                "reasons": [asdict(item) for item in assessment.coded_reasons],
                "uncertainties": [asdict(item) for item in assessment.coded_uncertainties],
            })
        return {"assessments": records, "explanations": explanations}


def run_aegis(spectra: SpectraResult) -> AegisResult:
    """Assess the validated Spectra result, including any verified holding links."""
    return AegisResult(spectra, assess_accounts(spectra))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="path to a Spectra input fixture")
    parser.add_argument("--evidence", type=Path, help="path to a JSON array of v1 investigation evidence")
    parser.add_argument("--include-reasons", action="store_true", help="include coded review explanations")
    args = parser.parse_args()
    try:
        payload = json.loads(args.fixture.read_bytes())
        evidence = [] if args.evidence is None else json.loads(args.evidence.read_bytes())
        if not isinstance(evidence, list):
            raise ValueError("Aegis evidence file must contain a JSON array")
        result = run_aegis(run_spectra(payload))
        if args.include_reasons:
            output = result.review_handoff(evidence=evidence)
        else:
            output = result.bystander_assessments(evidence=evidence)
        print(json.dumps(output, indent=2, allow_nan=False))
    except (ValueError, OSError, ValidationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
