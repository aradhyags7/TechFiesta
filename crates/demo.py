"""Rehearse the synthetic native handoff or show a pinned offline recording."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SCHEMAS = ROOT.parent / "contracts/schemas/v1"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def schema(name, value):
    from jsonschema import Draft202012Validator, FormatChecker

    spec = read(SCHEMAS / (name + ".schema.json"))
    Draft202012Validator(spec, format_checker=FormatChecker()).validate(value)


def cli(binary, command, data):
    proc = subprocess.run([binary, command], input=json.dumps(data), text=True,
                          capture_output=True, timeout=60, check=True)
    return json.loads(proc.stdout)


def job_for(simulation):
    job = read(ROOT / "stratum-cli/tests/job.json")
    batch = job["batch"] = simulation["batch"]
    ids = [row["transaction_id"] for row in batch]
    manifest = job["manifest"]
    manifest["graph"].update(transaction_ids=ids, graph_id="demo-graph")
    manifest["snapshot"].update(graph_id="demo-graph", snapshot_id="demo-snapshot")
    manifest["source_sequence"] = simulation["source_sequence"]
    manifest["history"] = dict(
        visibility="observed", model_version="fixture-v1",
        model_cutoff="2025-12-01T00:00:00Z",
        candidate_as_of=manifest["snapshot"]["as_of"],
        arrivals=[dict(transaction_id=row["transaction_id"], available_at=row["timestamp"])
                  for row in batch])
    job["config"]["candidate"]["snapshot_id"] = "demo-snapshot"
    job["config"]["trace_limit"] = 10
    job["request"].update(snapshot_id="demo-snapshot", run_id="demo-full",
                          seed_transaction_ids=ids[:1])
    return job


def stable(response):
    result = deepcopy(response)
    result["v1"]["metrics"].pop("elapsed_ms")
    return result


def validate_run(job, response):
    schema("engine/afce-request", job["request"])
    v1 = response["v1"]
    result = v1["result"]
    schema("engine/afce-result", result)
    schema("engine/search-metrics", v1["metrics"])
    run = job["request"]["run_id"]
    require(result["run_id"] == v1["metrics"]["run_id"] == run and
            result["snapshot_id"] == job["request"]["snapshot_id"], "run mismatch")
    events = {e["transaction_id"]: e for e in job["batch"]}
    remaining = {key: row["amount_minor"] for key, row in events.items()}
    for key, name in [("allocation", "engine/flow-allocation"),
                      ("evidence", "investigation/evidence")]:
        records = v1["allocations" if key == "allocation" else key]
        require([r[key + "_id"] for r in records] == result[key + "_ids"], "broken references")
        for row in records:
            schema(name, row)
            require(row["run_id"] == run, "foreign record")
    for row in v1["allocations"]:
        key = row["transaction_id"]
        remaining[key] -= row["amount_minor"]
        require(remaining[key] >= 0 and row["currency"] == events[key]["currency"],
                "capacity or currency mismatch")
    lead = response["manifest"]["leads"][0]
    support = lead["support"]
    start, end = events
    require(support["transitions"] == [{"from": start, "to": end, "amount_minor": 800}]
            and support["currency"] == "INR" and support["rank"] == 1
            and support["numerator"] == "8000000"
            and support["unresolved_seed_minor"] == str(remaining[start])
            and support["events"] == [
                dict(transaction_id=k, observed_minor=events[k]["amount_minor"],
                     residual_minor=remaining[k], injected_minor=800 if k == start else 0,
                     terminated_minor=800 if k == end else 0) for k in sorted(events)
            ], "inconsistent support")
    require(lead["paths"] == [[list(events), 800]] and lead["source_minor"] == "800"
            and lead["allocations"] == v1["allocations"]
            and [lead["evidence"]] == v1["evidence"]
            and sorted(lead["evidence"]["transaction_ids"]) == sorted(events)
            and {a["transaction_id"]: a["amount_minor"] for a in v1["allocations"]}
            == dict.fromkeys(events, 800), "unexpected fixture witness")
    partial = job["request"]["max_states"] == 1
    trace = response["trace"]
    require(trace["stop"] == ("state_limit" if partial else "frontier_empty")
            and trace["certified"] == (not partial)
            and result["budget_exhausted"] == partial
            and trace["explored"] == v1["metrics"]["explored"]
            and trace["explored"] <= job["request"]["max_states"], "incorrect stop status")


def rehearse(binary):
    import stratum_native as native
    from stratum_native import _native

    plan = read(ROOT / "stratum-simulator/tests/schedule.json")
    schema("simulation/scenario", plan["scenario"])
    schema("simulation/configuration", plan["configuration"])
    sim = native.generate_simulation(plan)
    require(sim == cli(binary, "simulate", plan), "simulator disagreement")
    schema("simulation/simulation-result", sim["result"])
    job = job_for(sim)
    for event in job["batch"]:
        schema("domain/transaction", event)
    for key in ("graph", "snapshot"):
        schema("domain/" + key, job["manifest"][key])
    schema("ml/candidate-ring", job["config"]["candidate"])
    limited = deepcopy(job)
    limited["request"].update(run_id="demo-partial", max_states=1)
    scenario = dict(schema_version="1.0.0", run_id=job["request"]["run_id"],
                    scenario_id="demo-exclude-B", excluded_account_ids=["B"])
    schema("engine/counterfactual-request", scenario)
    handle = native.load_snapshot(job["batch"], job["manifest"])
    try:
        def search(data):
            return native.run_afce(handle, data["request"], data["config"])

        partial, full = search(limited), search(job)
        for data, result in [(limited, partial), (job, full)]:
            validate_run(data, result)
            other = cli(binary, "afce", data)
            validate_run(data, other)
            require(stable(result) == stable(other), "AFCE disagreement")
        original = deepcopy(full)
        prism = native.run_prism(handle, full, scenario)
        require(full == original and stable(search(job)) == stable(original),
                "Prism changed baseline")
        other = cli(binary, "prism", dict(batch=job["batch"], manifest=job["manifest"],
                                         baseline=original, request=scenario))
        for response in (prism, other):
            schema("engine/counterfactual-result", response["result"])
            simulated = response["simulated"]["v1"]
            schema("engine/afce-result", simulated["result"])
            schema("engine/search-metrics", simulated["metrics"])
            require(response["result"]["baseline_run_id"] == scenario["run_id"]
                    and response["result"]["scenario_id"] == scenario["scenario_id"]
                    and response["result"]["simulated_run_id"] == simulated["result"]["run_id"]
                    == simulated["metrics"]["run_id"] != scenario["run_id"]
                    and simulated["result"]["snapshot_id"] == job["request"]["snapshot_id"]
                    and not any((simulated["evidence"], simulated["allocations"],
                                 simulated["result"]["allocation_ids"],
                                 simulated["result"]["evidence_ids"])), "invalid overlay")
        require(dict(prism, simulated=stable(prism["simulated"])) ==
                dict(other, simulated=stable(other["simulated"])), "Prism disagreement")
        comparison = prism["comparisons"][0]
        require(prism["baseline_manifest_sha256"] == full["manifest_sha256"]
                and prism["excluded_event_count"] == 2
                and comparison["status"] == "no_eligible_seeds"
                and comparison["source_delta_minor"] == "800"
                and comparison["certified_comparison"], "unexpected exclusion")
    finally:
        native.close_snapshot(handle)
    return dict(version=1, plan=plan, simulation=sim, job=job, partial_request=limited["request"],
                partial=partial, baseline=full, scenario=scenario, prism=prism,
                cli_sha256=digest(binary), wheel_module_sha256=digest(Path(_native.__file__)),
                adapter_sha256=digest(Path(native.__file__)), demo_sha256=digest(Path(__file__)),
                schema_files={p.relative_to(SCHEMAS).as_posix(): digest(p)
                              for p in sorted(SCHEMAS.rglob("*.schema.json"))})


def freeze(path, record):
    raw = json.dumps(record, sort_keys=True, allow_nan=False, indent=2).encode()
    with path.open("xb") as out:
        out.write(raw)
    return sha256(raw).hexdigest()


def replay(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "recording digest mismatch")
    record = json.loads(raw)
    require(record["version"] == 1, "unsupported recording")
    return record


def show(record, mode):
    print(mode, "| synthetic fixture | human review only")
    print("Fixture candidate score", record["job"]["config"]["candidate"]["score"])
    for row in record["job"]["batch"]:
        print(row["source_account_id"], "->", row["destination_account_id"],
              row["amount_minor"], row["currency"], "minor units", row["transaction_id"])
    for key in ("partial", "baseline"):
        trace = record[key]["trace"]
        print(key, trace["stop"], trace["explored"], "state(s), certified", trace["certified"])
    lead = record["baseline"]["manifest"]["leads"][0]
    print("Attributed source", lead["source_minor"], "INR minor units, evidence",
          lead["evidence"]["evidence_id"])
    delta = record["prism"]["comparisons"][0]
    print("Hypothetical exclusion of B", delta["status"], "source delta",
          delta["source_delta_minor"], "INR minor units")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    default = ROOT / "target/release" / ("stratum-cli.exe" if os.name == "nt" else "stratum-cli")
    live = modes.add_parser("freeze")
    live.add_argument("path", type=Path)
    live.add_argument("--cli", type=Path, default=default)
    offline = modes.add_parser("replay")
    offline.add_argument("path", type=Path)
    offline.add_argument("sha256")
    args = parser.parse_args()
    if args.mode == "freeze":
        record = rehearse(args.cli.resolve())
        checksum = freeze(args.path, record)
        show(record, "LIVE VERIFIED")
        print("Recording SHA-256", checksum)
    else:
        show(replay(args.path, args.sha256), "OFFLINE RECORDING")


if __name__ == "__main__":
    main()
