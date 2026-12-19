"""Run from the repo root with the reference package on PYTHONPATH."""
import json
import random
import subprocess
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
    for seed, inputs in enumerate(cases):
        answer, replay = results[2 * seed:2 * seed + 2]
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
    print(f"{len(cases)} cases matched both oracles and reversed-input replay")


if __name__ == "__main__":
    main()
