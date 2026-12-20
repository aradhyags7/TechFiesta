"""Produce v1 Aegis review records from a synthetic Spectra fixture."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from jsonschema import ValidationError

from ..spectra.pipeline import SpectraResult, _validator, run_spectra
from .assessment import Assessment, assess_accounts


@dataclass(frozen=True)
class AegisResult:
    """Keep the snapshot, hypotheses and review explanations alongside v1 output."""

    spectra: SpectraResult
    assessments: tuple[Assessment, ...]

    def bystander_assessments(self) -> list[dict[str, object]]:
        """Validate the entire handoff before returning any records."""
        validator = _validator("intelligence/bystander-assessment")
        records = []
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
            records.append(record)
        return records


def run_aegis(spectra: SpectraResult) -> AegisResult:
    """Assess the validated Spectra result, including any verified holding links."""
    return AegisResult(spectra, assess_accounts(spectra))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="path to a Spectra input fixture")
    args = parser.parse_args()
    try:
        payload = json.loads(args.fixture.read_bytes())
        result = run_aegis(run_spectra(payload))
        print(json.dumps(result.bystander_assessments(), indent=2, allow_nan=False))
    except (ValueError, OSError, ValidationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
