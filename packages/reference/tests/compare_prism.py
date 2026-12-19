"""Cross-check the installed Prism wheel against fresh, physically filtered rows."""
import json

import stratum_native as native
from compare import case, encode, validator
from stratum_reference import enumerate_paths, exhaustive, highs
from stratum_reference.handoff import check_leads

REQUEST = validator("engine/counterfactual-request")
RESULT = validator("engine/counterfactual-result")


def check(seed):
    rows, seeds, depth, gap, horizon = case(seed)
    data = json.loads(encode(rows, seeds, depth, gap, horizon))
    manifest = dict(dataset_id="synthetic", graph=data["graph"], snapshot=data["snapshot"],
                    source_sequence=data["sequence"])
    candidate = dict(schema_version="1.0.0", ring_id="C", snapshot_id="S",
                     account_ids=["A", "B"], score=0.5)
    config = dict(candidate=candidate, depth=depth, gap_seconds=gap, horizon_seconds=horizon,
                  max_paths=1000, observed_at=manifest["snapshot"]["as_of"], overlap_bps=5000)
    handle = native.load_snapshot(data["rows"], manifest)
    try:
        baseline = native.run_afce(handle, data["request"], config)
        denominator = 10000 * sum(e.amount for e in rows if e.key in seeds)
        check_leads(baseline, *enumerate_paths(rows, seeds, depth, gap, horizon), denominator)
        for account in manifest["graph"]["account_ids"]:
            request = dict(schema_version="1.0.0", scenario_id=f"{seed}-{account}", run_id="R",
                           excluded_account_ids=[account])
            REQUEST.validate(request)
            response = native.run_prism(handle, baseline, request)
            RESULT.validate(response["result"])
            diff = response["comparisons"][0]
            keep = [e for e in rows if account not in (e.src, e.dst)]
            ids = {e.key for e in keep}
            eligible = [key for key in seeds if key in ids]
            cap, paths = enumerate_paths(keep, eligible, depth, gap, horizon) if eligible else ({}, {})
            score = int(diff["simulated_numerator"])
            check_leads(response["simulated"], cap, paths, denominator)
            for solver in (exhaustive, highs):
                expected = solver(cap, paths)
                if expected.status != "optimal" or expected.objective != score:
                    raise AssertionError((seed, account, solver.__name__, expected, diff))
            if (not diff["certified_comparison"] or int(diff["denominator"]) != denominator
                    or int(diff["objective_delta_numerator"]) < 0
                    or response["excluded_event_count"] != len(rows) - len(keep)
                    or set(diff["eligible_seed_ids"]) != set(eligible)
                    or any(row["transaction_id"] not in ids
                           for row in response["simulated"]["v1"]["allocations"])):
                raise AssertionError((seed, account, diff))
        replay = native.run_afce(handle, data["request"], config)
        if baseline["manifest_sha256"] != replay["manifest_sha256"]:
            raise AssertionError(f"baseline changed for seed {seed}")
    finally:
        native.close_snapshot(handle)


if __name__ == "__main__":
    for index in range(100):
        check(index)
    print("600 exclusions matched both filtered-ledger oracles. 100 baseline replays unchanged.")
