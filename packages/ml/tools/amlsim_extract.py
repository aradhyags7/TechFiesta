"""Generate and export a versioned AMLSim account-scale benchmark dataset."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


AMLSIM_REVISION = "7338a4bcb1af9bcfea2201ad7daccfe2a4d569ca"
DATASET_ID = "amlsim-24k"
ACCOUNT_COUNT = 24_086
SEED = 42
DAYS = 91
BASE_DATE = date(2017, 1, 1)
REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_VERSION = "1.0.0"


def external_path(value):
    path = Path(value).resolve()
    if path.is_relative_to(REPO_ROOT):
        raise ValueError("Use a path outside the repository for generated data")
    return path


def git(checkout, *args):
    return subprocess.check_output(["git", "-C", str(checkout), *args], text=True).strip()


def prepare(checkout, work, seed=SEED):
    if git(checkout, "rev-parse", "HEAD") != AMLSIM_REVISION or git(checkout, "status", "--porcelain"):
        raise ValueError("Use a clean checkout of the pinned AMLSim revision")
    work.mkdir()
    params = work / "parameters"
    shutil.copytree(checkout / "paramFiles" / "10K", params)
    config = json.loads((checkout / "conf.json").read_text(encoding="utf-8"))
    config["general"].update(random_seed=seed, simulation_name=DATASET_ID, total_steps=DAYS,
                             base_date=BASE_DATE.isoformat())
    config["input"]["directory"] = params.name
    account_file = params / config["input"]["accounts"]
    with account_file.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        groups = list(reader)
    for group in groups:
        group["count"] = 2 * int(group["count"])
    if sum(group["count"] for group in groups) != ACCOUNT_COUNT:
        raise ValueError("Unexpected account counts in the pinned 10K parameters")
    with account_file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(groups)
    normal_file = params / config["input"]["normal_models"]
    with normal_file.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        models = list(reader)
    for model in models:
        if model["type"] == "periodical":
            model["count"] = 2 * ACCOUNT_COUNT
    with normal_file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(models)
    config_path = work / "config.json"
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    (work / config["output"]["directory"]).mkdir()

    # Keep NetworkX 1.11 and AMLSim's graph logic compatible with modern Python and Windows CSV output.
    launcher = """
import builtins, fractions, math, os, random, runpy, sys
fractions.gcd = math.gcd
original_sample = random.sample
def sample(population, *args, **kwargs):
    if isinstance(population, (set, frozenset)):
        population = sorted(population)
    return original_sample(population, *args, **kwargs)
random.sample = sample
original_open = builtins.open
def open_csv(path, mode='r', *args, **kwargs):
    if mode == 'w' and os.fspath(path).endswith('.csv'):
        kwargs.setdefault('newline', '')
    return original_open(path, mode, *args, **kwargs)
builtins.open = open_csv
script = sys.argv.pop(1)
sys.path.insert(0, sys.argv.pop(1))
runpy.run_path(script, run_name='__main__')
"""
    scripts = checkout / "scripts"
    env = dict(os.environ, PYTHONHASHSEED="0", RANDOM_SEED=str(seed))
    subprocess.run([sys.executable, "-c", launcher, str(scripts / "transaction_graph_generator.py"),
                    str(scripts), str(config_path)], cwd=work, env=env, check=True)


def csv_rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        yield from csv.DictReader(handle)


def json_line(handle, value):
    handle.write(json.dumps(value, separators=(",", ":")) + "\n")


def utc_day(step):
    return f"{BASE_DATE + timedelta(days=step)}T00:00:00Z"


def file_info(path):
    with path.open("rb") as handle:
        return {"sha256": hashlib.file_digest(handle, "sha256").hexdigest(), "bytes": path.stat().st_size}


def export(work, output):
    config_file = work / "config.json"
    config = json.loads(config_file.read_text(encoding="utf-8"))
    seed = config["general"]["random_seed"]
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("Expected a nonnegative Java-compatible simulator seed")
    if config["general"] != {"random_seed": seed, "simulation_name": DATASET_ID, "total_steps": DAYS,
                             "base_date": BASE_DATE.isoformat()}:
        raise ValueError("Unexpected AMLSim run configuration")
    generated = work / config["temporal"]["directory"] / DATASET_ID
    accounts_file = generated / config["temporal"]["accounts"]
    alerts_file = generated / config["temporal"]["alert_members"]
    logs = work / config["output"]["directory"] / DATASET_ID
    log_file = logs / config["output"]["transaction_log"]
    counter_file = logs / config["output"]["counter_log"]
    daily_source = [(int(row["step"]), int(row["normal"]) + int(row["SAR"])) for row in csv_rows(counter_file)]
    if [step for step, _ in daily_source] != list(range(DAYS)):
        raise ValueError("AMLSim's transaction counter does not cover the complete simulation")
    account_ids = set()
    accounts = []
    for row in csv_rows(accounts_file):
        account_id = row["ACCOUNT_ID"]
        if not account_id or account_id in account_ids:
            raise ValueError("Missing or duplicate simulator account ID")
        account_ids.add(account_id)
        accounts.append({"schema_version": SCHEMA_VERSION, "dataset_id": DATASET_ID, "account_id": account_id})
    if len(accounts) != ACCOUNT_COUNT:
        raise ValueError(f"Expected {ACCOUNT_COUNT} simulator accounts, got {len(accounts)}")

    # Stage all records together so a failed export never publishes a manifest for a partial extract.
    if output.exists():
        raise FileExistsError(output)
    stage = output.with_name(output.name + ".incomplete")
    stage.mkdir()
    truth = stage / "truth"
    truth.mkdir()
    with (stage / "accounts.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in accounts:
            json_line(handle, row)

    alert_members = set()
    alert_ids = set()
    with (truth / "alert-membership.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in csv_rows(alerts_file):
            pair = row["alertID"], row["accountID"]
            first, last = int(row["startStep"]), int(row["endStep"])
            if pair in alert_members or pair[1] not in account_ids or not 0 <= first <= last < DAYS:
                raise ValueError(f"Invalid simulator alert membership: {pair!r}")
            if row["isSAR"] not in {"true", "false"}:
                raise ValueError(f"Unexpected simulator alert flag: {row['isSAR']!r}")
            alert_ids.add(pair[0])
            alert_members.add(pair)
            json_line(handle, {"dataset_id": DATASET_ID, "alert_id": pair[0], "account_id": pair[1],
                               "typology": row["reason"], "is_main": row["isMain"] == "true",
                               "is_sar": row["isSAR"] == "true", "start_day": utc_day(first), "end_day": utc_day(last)})

    counts = Counter(raw_transactions=0, unresolved_endpoint_rows=0, invalid_amount_rows=0)
    daily = Counter()
    raw_daily = Counter()
    seen = set()
    with (stage / "transactions.jsonl").open("w", encoding="utf-8", newline="\n") as ledger, (
        truth / "alert-transactions.jsonl"
    ).open("w", encoding="utf-8", newline="\n") as flags, (
        stage / "rejected-rows.jsonl"
    ).open("w", encoding="utf-8", newline="\n") as rejected:
        for ordinal, row in enumerate(csv_rows(log_file), start=1):
            step = int(row["step"])
            if not 0 <= step < DAYS:
                raise ValueError(f"Transaction outside the simulated window at source record {ordinal}")
            counts["raw_transactions"] += 1
            raw_daily[step] += 1
            source, destination = row["nameOrig"], row["nameDest"]
            if source not in account_ids or destination not in account_ids:
                counts["unresolved_endpoint_rows"] += 1
                json_line(rejected, {"source_record": ordinal, "reason": "unresolved_endpoint"})
                continue
            cents = Decimal(row["amount"]) * 100
            if not cents.is_finite() or cents != cents.to_integral_value() or not 0 < cents <= 9_007_199_254_740_991:
                counts["invalid_amount_rows"] += 1
                json_line(rejected, {"source_record": ordinal, "reason": "invalid_amount_minor"})
                continue
            tx_id = f"amlsim-tx-{ordinal}"
            timestamp = utc_day(step)
            json_line(ledger, {"schema_version": SCHEMA_VERSION, "dataset_id": DATASET_ID, "transaction_id": tx_id,
                               "source_account_id": source, "destination_account_id": destination,
                               "amount_minor": int(cents), "currency": "USD", "timestamp": timestamp})
            counts["linked_transfers"] += 1
            daily[timestamp] += 1
            seen.update((source, destination))
            alert_id = row["alertID"]
            if alert_id in alert_ids:
                if row["isSAR"] not in {"0", "1", "false", "true"}:
                    raise ValueError(f"Invalid simulator transaction flag at source record {ordinal}")
                json_line(flags, {"dataset_id": DATASET_ID, "transaction_id": tx_id, "alert_id": alert_id,
                                  "is_sar": row["isSAR"] in {"1", "true"}})
                counts["linked_alert_transfers"] += 1
            elif alert_id != "-1" or row["isSAR"] != "0":
                raise ValueError(f"Unexpected alert context at source record {ordinal}")

    if not daily or not alert_members or not counts["linked_alert_transfers"]:
        raise ValueError("Expected an observed ledger and planted alerts in the export")
    if any(raw_daily[step] != count for step, count in daily_source):
        raise ValueError("Raw transaction log disagrees with AMLSim's daily transaction counters")
    source_files = [config_file, accounts_file, alerts_file, log_file, counter_file,
                    *sorted((work / "parameters").glob("*.csv"))]
    artifacts = sorted(path for path in stage.rglob("*.jsonl"))
    manifest = {
        "manifest_version": SCHEMA_VERSION, "dataset_id": DATASET_ID, "dataset_version": "1.0.0",
        "mode": "synthetic", "simulator": {"name": "IBM AMLSim", "revision": AMLSIM_REVISION, "seed": seed,
                                           "parameters": "10K account groups doubled, periodical activity expanded"},
        "observation_start": utc_day(0), "observation_end_exclusive": utc_day(DAYS),
        "first_transfer_day": min(daily), "last_transfer_day": max(daily), "timestamp_precision": "day",
        "currency": "USD", "minor_unit_exponent": 2,
        "transaction_id_source": "One-based CSV data record ordinal in the hashed raw Java transaction log",
        "counts": {"accounts": len(accounts), "accounts_with_linked_transfers": len(seen),
                   "accounts_without_linked_transfers": len(accounts) - len(seen),
                   "planted_alerts": len(alert_ids), "alert_memberships": len(alert_members), **counts},
        "daily_transfer_counts": dict(sorted(daily.items())),
        "source_sha256": {path.relative_to(work).as_posix(): file_info(path)["sha256"] for path in source_files},
        "artifacts": {path.relative_to(stage).as_posix(): file_info(path) for path in artifacts},
    }
    (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    stage.rename(output)
    print(json.dumps(manifest["counts"]))
    print(f"Wrote {output / 'manifest.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("prepare", help="Generate the inputs for the AMLSim Java simulator")
    generate.add_argument("checkout", type=Path)
    generate.add_argument("work", type=external_path)
    generate.add_argument("--seed", type=int, default=SEED)
    extract = commands.add_parser("extract", help="Export a completed run and its manifest")
    extract.add_argument("work", type=external_path)
    extract.add_argument("output", type=external_path)
    args = parser.parse_args()
    if args.command == "prepare":
        if not 0 <= args.seed < 2**31:
            parser.error("seed must be between 0 and 2147483647")
        prepare(args.checkout.resolve(strict=True), args.work, args.seed)
    else:
        export(args.work, args.output)


if __name__ == "__main__":
    main()
