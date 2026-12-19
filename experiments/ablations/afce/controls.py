"""Synthetic ablations for eligibility, duplicate decisions and lead grouping."""
import json
import sys
from collections import Counter
from pathlib import Path

import stratum_native as native

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages/reference/src"))
sys.path.insert(0, str(ROOT / "packages/reference/tests"))
from compare import case, encode
from stratum_reference import enumerate_paths, exhaustive, verify


def topology(rows, seeds, depth):
    out = set()
    index = {e.key: e for e in rows}
    stack = [(s,) for s in seeds]
    while stack:
        partial = stack.pop()
        prev = index[partial[-1]]
        for e in rows:
            if e.key in partial or e.src != prev.dst or e.currency != prev.currency:
                continue
            candidate = partial + (e.key,)
            out.add(candidate)
            if len(candidate) < depth:
                stack.append(candidate)
    return out


def enumerate_decisions(cap, paths, canonical):
    # Independently enumerate positive allocations with or without
    # permutations of their commit order. Unchosen coordinates stay zero.
    keys = list(paths)
    visits = 0
    best = 0
    seen = set()

    def visit(vector, start):
        nonlocal visits, best
        score = verify(cap, paths, vector)
        visits += 1
        best = max(best, score)
        seen.add(tuple(vector))
        for i in range(start, len(keys)):
            if vector[i]:
                continue
            for x in range(1, min(cap[e] for e in keys[i]) + 1):
                trial = vector.copy()
                trial[i] = x
                try:
                    verify(cap, paths, trial)
                except ValueError:
                    break
                visit(trial, i+1 if canonical else 0)
    visit([0] * len(keys), 0)
    return visits, best, seen


def run(seed):
    inputs = case(seed)
    rows, seeds, depth, gap, horizon = inputs
    cap, paths = enumerate_paths(*inputs)
    candidates = topology(rows, seeds, depth)
    if not paths.keys() <= candidates:
        raise AssertionError("missing topology path")
    result = Counter(cases=1, topology=len(candidates), eligible=len(paths))
    try:
        verify(cap, paths, [min(cap[k] for k in p) for p in paths])
    except ValueError:
        result["overcommitted"] = 1

    if len(paths) <= 4:
        ordered, score, states = enumerate_decisions(cap, paths, True)
        raw, other, all_states = enumerate_decisions(cap, paths, False)
        if score != other or states != all_states or score != exhaustive(cap, paths).objective:
            raise AssertionError("canonical decision mismatch")
        result.update(small_cases=1, ordered=ordered, permutations=raw)

    data = json.loads(encode(*inputs))
    meta = dict(dataset_id="synthetic", graph=data["graph"], snapshot=data["snapshot"],
                source_sequence=data["sequence"])
    candidate = dict(schema_version="1.0.0", ring_id="C", snapshot_id="S",
                     account_ids=["A", "B"], score=0.5)
    config = dict(candidate=candidate, depth=depth, gap_seconds=gap, horizon_seconds=horizon,
                  max_paths=1000, observed_at=meta["snapshot"]["as_of"], keep=8)
    handle = native.load_snapshot(data["rows"], meta)
    try:
        refs = None
        for threshold in (5000, 10000):
            answer = native.run_afce(handle, data["request"], dict(config, overlap_bps=threshold))
            leads = answer["manifest"]["leads"]
            ids = [lead["hypothesis_id"] for lead in leads]
            current = (ids, answer["v1"]["allocations"], answer["v1"]["evidence"])
            if refs is not None and refs != current:
                raise AssertionError("grouping changed attribution")
            refs = current
            result[f"groups_{threshold}"] = len({lead["representative_id"] for lead in leads})
            result["raw_leads"] = len(ids)
    finally:
        native.close_snapshot(handle)
    return result


if __name__ == "__main__":
    total = Counter()
    with Path(sys.argv[1]).open("x") as file:
        for seed in range(100):
            metrics = run(seed)
            total.update(metrics)
            print(json.dumps(dict(seed=seed, **metrics)), file=file)
    print(dict(total))
