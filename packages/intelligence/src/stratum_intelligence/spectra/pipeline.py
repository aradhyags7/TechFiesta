"""Run Spectra on a synthetic v1 fixture from a Stratum checkout."""

import argparse
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from math import isfinite
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

from .inputs import Record, SpectraInputs, load_spectra_inputs
from .native_paths import NativeManifest, NativeRunPaths, resolve_native_paths
from .role_rules import RoleProposal, propose_roles
from .temporal import HoldingLink


SCHEMAS = Path(__file__).resolve().parents[5] / "contracts/schemas/v1"
SINGLE_RECORDS = {
    "candidate_ring": "ml/candidate-ring",
    "snapshot": "domain/snapshot",
    "graph": "domain/graph",
}
RECORD_LISTS = {
    "transactions": "domain/transaction",
    "requests": "engine/afce-request",
    "results": "engine/afce-result",
    "allocations": "engine/flow-allocation",
}


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_bytes())
    return Draft202012Validator(
        schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


@dataclass(frozen=True)
class SpectraResult:
    """Retain the snapshot and explanations alongside the wire-format roles."""

    inputs: SpectraInputs
    proposals: dict[str, RoleProposal]
    holding_links: tuple[HoldingLink, ...] = ()
    native_paths: tuple[NativeRunPaths, ...] = ()

    def account_roles(self) -> list[dict[str, str | float]]:
        validator = _validator("intelligence/account-role")
        records = []
        for account_id in sorted(self.inputs.ring_account_ids):
            proposal = self.proposals[account_id]
            record = {
                "schema_version": "1.0.0",
                "account_id": account_id,
                "ring_id": self.inputs.ring_id,
                "snapshot_id": self.inputs.snapshot_id,
                "role": proposal.role,
                "confidence": proposal.confidence,
            }
            validator.validate(record)
            records.append(record)
        return records


def run_spectra(
    payload: Record, *, holding_links: Iterable[HoldingLink] = (), native_manifests: Iterable[NativeManifest] = (),
) -> SpectraResult:
    """Validate the fixture records, check references and propose roles."""
    fields = SINGLE_RECORDS.keys() | RECORD_LISTS.keys()
    if not isinstance(payload, Mapping) or payload.keys() != fields:
        raise ValueError("expected a Spectra fixture with ring, snapshot, graph and AFCE inputs")
    for name, schema in SINGLE_RECORDS.items():
        _validator(schema).validate(payload[name])
    if not isfinite(payload["candidate_ring"]["score"]):
        raise ValueError("candidate score must be finite")
    for name, schema in RECORD_LISTS.items():
        if not isinstance(payload[name], list):
            raise ValueError(f"{name} must be an array")
        validator = _validator(schema)
        for record in payload[name]:
            validator.validate(record)

    inputs = load_spectra_inputs(**payload)
    links = tuple(holding_links)
    native_paths = tuple(resolve_native_paths(inputs, source) for source in native_manifests)
    native_run_ids = {item.run_id for item in native_paths}
    if len(native_run_ids) != len(native_paths):
        raise ValueError("duplicate native AFCE manifest for one run")
    if any(link.run_id in native_run_ids for link in links):
        raise ValueError("holding links and a native AFCE manifest cannot both supply the same run")
    links += tuple(link for item in native_paths for link in item.holding_links)
    proposals = propose_roles(inputs, holding_links=links)
    return SpectraResult(inputs, proposals, links, native_paths)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="path to a Spectra input fixture")
    args = parser.parse_args()
    try:
        payload = json.loads(args.fixture.read_bytes())
        roles = run_spectra(payload).account_roles()
        print(json.dumps(roles, indent=2, allow_nan=False))
    except (ValueError, OSError, ValidationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
