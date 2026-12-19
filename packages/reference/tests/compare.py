"""Run from the repo root with the reference package on PYTHONPATH."""
import json
import random
import subprocess
from datetime import datetime
from pathlib import Path
from jsonschema import Draft202012Validator
from stratum_reference import Event, enumerate_paths, exhaustive, highs, verify


def case(seed):
    rng = random.Random(seed)
    edges = ["AB", "BC", "BD", "CE", "DE", "EF"]
    if seed % 2:
        edges = ["AB", "AB", "BC", "BA", "CA", "AC"]
    rows = []
    for i, (src, dst) in enumerate(edges):
        rows.append(Event(str(i), src, dst, rng.randint(1, 3), i + rng.randrange(2),
                          "USD" if i > 1 and rng.randrange(8) == 0 else "INR",
                          i if rng.randrange(4) else None))
    rng.shuffle(rows)
    seeds = ["0", "1"] if seed % 3 else ["0"]
    return rows, seeds, rng.randint(2, 4), rng.randint(1, 6), rng.randint(1, 7)


def encode(rows, seeds, depth, gap, horizon):
    version = {"schema_version": "1.0.0"}
    cutoff = "2026-01-01T00:00:10Z"
    return json.dumps(dict(
        depth=depth, gap=gap, horizon=horizon,
        rows=[dict(version, transaction_id=e.key, source_account_id=e.src,
                   destination_account_id=e.dst, amount_minor=e.amount,
                   dataset_id="synthetic", currency=e.currency,
                   timestamp=f"2026-01-01T00:00:{e.time:02d}Z") for e in rows],
        sequence={e.key: e.sequence for e in rows if e.sequence is not None},
        snapshot=dict(version, graph_id="G", snapshot_id="S", as_of=cutoff),
        graph=dict(version, graph_id="G", as_of=cutoff, account_ids=list("ABCDEF"),
                   transaction_ids=[e.key for e in rows]),
        request=dict(version, run_id="R", snapshot_id="S", ring_id="C",
                     seed_transaction_ids=seeds, max_states=100000)))


def validator(name):
    path = Path("contracts/schemas/v1") / (name + ".schema.json")
    return Draft202012Validator(json.loads(path.read_text()))


RESULT = validator("engine/afce-result")
METRICS = validator("engine/search-metrics")
ALLOCATION = validator("engine/flow-allocation")
EVIDENCE = validator("investigation/evidence")


def validate_records(sample, paths):
    records = sample["records"]
    if sample["drops"]:
        if records is not None:
            raise AssertionError("unmarked heuristic result")
        return
    result, metrics = records["result"], records["metrics"]
    RESULT.validate(result)
    METRICS.validate(metrics)
    metrics.pop("elapsed_ms")  # Timing can differ on replay.
    if metrics["explored"] != sample["popped"] or result["budget_exhausted"] == sample["certified"]:
        raise AssertionError("stop or accounting mismatch")
    used = {}
    for (path, _, _), amount in zip(paths, sample["vector"], strict=True):
        if amount:
            for key in path:
                used[key] = used.get(key, 0) + amount
    rows, evidence = records["allocations"], records["evidence"]
    if len(rows) != len(used) or len(evidence) != int(bool(used)):
        raise AssertionError("unexpected evidence or allocation count")
    for row in rows:
        ALLOCATION.validate(row)
        if row["currency"] != "INR" or row["amount_minor"] != used.pop(row["transaction_id"]):
            raise AssertionError("incorrect event debit")
    for item in evidence:
        EVIDENCE.validate(item)
        datetime.fromisoformat(item["observed_at"])
        if set(item["transaction_ids"]) != {r["transaction_id"] for r in rows}:
            raise AssertionError("unresolved evidence")
    if (result["allocation_ids"] != [r["allocation_id"] for r in rows]
            or result["evidence_ids"] != [e["evidence_id"] for e in evidence]
            or result["snapshot_id"] != "S"
            or any(r["run_id"] != "R" for r in [result, metrics, *rows, *evidence])):
        raise AssertionError("broken result references")


def main():
    cases = [case(seed) for seed in range(100)]
    lines = []
    for rows, *args in cases:
        lines.extend([encode(rows, *args), encode(rows[::-1], *args)])
    batch = subprocess.run(
        ["cargo", "run", "--quiet", "--manifest-path", "crates/Cargo.toml",
         "-p", "stratum-afce", "--example", "check_oracle"],
        input="\n".join(lines) + "\n", capture_output=True, text=True)
    if batch.returncode:
        raise RuntimeError(batch.stderr)
    results = [json.loads(line) for line in batch.stdout.splitlines()]
    if len(results) != len(lines):
        raise AssertionError("missing outputs")
    stats = {}
    for seed, inputs in enumerate(cases):
        answer, replay = results[2 * seed:2 * seed + 2]
        for run in (answer, replay):
            for sample in run["samples"]:
                validate_records(sample, run["paths"])
        cap, paths = enumerate_paths(*inputs)
        actual = {tuple(p): (q, x) for p, q, x in answer["paths"]}
        if (answer != replay or len(actual) != len(answer["paths"])
                or {p: q for p, (q, _) in actual.items()} != paths):
            raise AssertionError(f"path or replay mismatch at seed {seed}")
        score = verify(cap, paths, [actual[p][1] for p in paths])
        for solver in (exhaustive, highs):
            ref = solver(cap, paths)
            if ref.status != "optimal" or score != ref.objective or score != answer["score"]:
                raise AssertionError((seed, solver.__name__, score, ref, answer))
        previous = {}
        for sample in answer["samples"]:
            width, budget = sample["width"], sample["budget"]
            vector = dict(zip(actual, sample["vector"], strict=True))
            found = verify(cap, paths, [vector[p] for p in paths])
            if not previous.get(width, 0) <= found <= score or found != sample["score"]:
                raise AssertionError((seed, "incumbent", sample))
            previous[width] = found
            if sample["popped"] > budget or (sample["certified"] and found != score):
                raise AssertionError((seed, "budget or certificate", sample))
            if sample["drops"]:
                if sample["upper"] is not None or sample["certified"] or width is None:
                    raise AssertionError((seed, "uncovered bound", sample))
            elif sample["upper"] < score:
                raise AssertionError((seed, "unsafe bound", sample))
            if width is None and budget == 100000 and not sample["certified"]:
                raise AssertionError((seed, "incomplete replay", sample))
            hits, gap = stats.get((width, budget), (0, 0))
            stats[width, budget] = (hits + (found == score), gap + (score - found))
    print(f"{len(cases)} cases matched both oracles and reversed-input replay")
    for (width, budget), (hits, gap) in stats.items():
        print(f"width={width} budget={budget} optimal={hits}/{len(cases)} "
              f"mean numerator gap={gap / len(cases):.2f}")


if __name__ == "__main__":
    main()
