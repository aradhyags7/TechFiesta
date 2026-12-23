"""Run the Phase 1 ML and investigation checks against synthetic fixtures."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from unittest import TestCase

from run_afce_fixture import file_sha256
from run_amlsim_validation import run as run_amlsim
from run_combined_case_alert import run as run_combined_case
from run_weekly_replay import run as run_weekly_replay
from structural_role_fixture import run_structural_roles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample_tx_csv", type=Path, help="Path to the IBM AMLSim sample's tx.csv")
    parser.add_argument("native_cli", type=Path, help="Path to the built native stratum-cli executable")
    parser.add_argument("--report", type=Path, help="Write a new local JSON report after all checks pass")
    args = parser.parse_args()
    sample = args.sample_tx_csv.resolve(strict=True)
    binary = args.native_cli.resolve(strict=True)

    amlsim = run_amlsim(sample, binary)
    roles = run_structural_roles(binary)
    weekly = run_weekly_replay(report=None)
    combined = run_combined_case(binary, report=None)
    early, = [case for case in weekly if case["case"] == "early"]
    check = TestCase()
    check.assertEqual(combined["timeline"], early["timeline"])
    check.assertEqual([combined["emergence"]], early["emergence"])
    print(json.dumps({"status": "passed", "amlsim": amlsim["summary"], "structural_roles": list(roles),
                      "weekly_cases": [case["case"] for case in weekly],
                      "combined_case": combined["explanation"]["case_id"]}))

    if args.report is not None:
        report = {
            "mode": "phase1_synthetic_validation", "amlsim_sample_sha256": file_sha256(sample),
            "native_cli_sha256": file_sha256(binary),
            "libraries": {name: version(name) for name in ("torch", "torch-geometric", "leidenalg", "ruptures")},
            "amlsim": amlsim, "structural_roles": roles, "weekly_replay": weekly, "combined_case": combined,
        }
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, allow_nan=False)
            handle.write("\n")
        print(f"Wrote Phase 1 synthetic validation report to {args.report}")


if __name__ == "__main__":
    main()
