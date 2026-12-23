"""Export independently selectable Stratum Lab fixtures."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .combined import generate_combined
from .scenario_stream import GroundTruth
from .scenarios import SCENARIO_IDS, generate_scenario
from .transactions import Transaction


def write_fixture(
    output: Path, transactions: list[Transaction], truth: GroundTruth | list[GroundTruth]
) -> None:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")
    with TemporaryDirectory(dir=output.parent) as temporary:
        staged = Path(temporary) / "fixture"
        (staged / "engine").mkdir(parents=True)
        (staged / "evaluation").mkdir()
        for relative_path, payload in (
            ("engine/transactions.json", transactions),
            ("evaluation/ground-truth.json", truth),
        ):
            (staged / relative_path).write_text(
                json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
        staged.rename(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario_id", choices=(*SCENARIO_IDS, "all"))
    parser.add_argument("output", type=Path, help="new directory for this fixture")
    parser.add_argument(
        "--also", action="append", choices=SCENARIO_IDS, default=[],
        help="add another scenario to this dataset; may be repeated",
    )
    parser.add_argument("--dataset-id", default="stratum-lab-fixture-v1")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--account-count", type=int, default=6)
    parser.add_argument("--event-count", type=int, default=12)
    args = parser.parse_args()

    try:
        settings = dict(
            dataset_id=args.dataset_id,
            seed=args.seed,
            account_count=args.account_count,
            event_count=args.event_count,
            start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
            currency="INR",
        )
        if args.scenario_id == "all":
            if args.also:
                parser.error("--also cannot be used with all")
            transactions, truth = generate_combined(SCENARIO_IDS, **settings)
        elif args.also:
            transactions, truth = generate_combined([args.scenario_id, *args.also], **settings)
        else:
            transactions, truth = generate_scenario(args.scenario_id, **settings)
        write_fixture(args.output, transactions, truth)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
