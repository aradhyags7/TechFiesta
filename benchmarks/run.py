"""AFCE synthetic measurements. Run from the repository root."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/reference/src"))
sys.path.insert(0, str(ROOT / "packages/reference/tests"))
from compare import case, encode
from stratum_reference import Event, enumerate_paths, exhaustive, highs, verify


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def percentiles(values):
    values = sorted(values)
    return {f"p{p}": values[math.ceil(len(values)*p/100)-1] for p in (50, 95, 99)}


def peak(process):
    info = process.memory_info()
    if hasattr(info, "peak_wset"):
        return info.peak_wset
    hwm = Path(f"/proc/{process.pid}/status")
    if hwm.exists():
        for line in hwm.read_text().splitlines():
            if line.startswith("VmHWM:"):
                return 1024 * int(line.split()[1])
    return None


class Runner:
    def __init__(self, binary, mode):
        self.proc = subprocess.Popen([str(binary.resolve()), mode], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.process = psutil.Process(self.proc.pid)

    def run(self, key, data):
        start = time.perf_counter_ns()
        print(key, data, sep="\t", file=self.proc.stdin, flush=True)
        result = self.proc.stdout.readline()
        elapsed = time.perf_counter_ns() - start
        if not result:
            raise RuntimeError(f"runner exited {self.proc.wait()}")
        row = json.loads(result)
        row["roundtrip"] = elapsed
        return row

    def close(self):
        self.proc.stdin.close()
        if self.proc.wait(timeout=30):
            raise RuntimeError("benchmark process failed")


def hub(n):
    # One large receipt and many small exits exercise repeated residual queries.
    rows = [Event("in", "A", "B", 2*n, 0)]
    rows += [Event(f"out-{i:05}", "B", "C", 1 + i % 3, 1 + i % 9) for i in range(n)]
    return rows, ["in"], 2, 10, 10


def check_vector(cap, paths, amounts, score):
    vector = [amounts.get(str(i), 0) for i in range(len(paths))]
    if sum(x > 0 for x in vector) != len(amounts) or verify(cap, paths, vector) != score:
        raise AssertionError("invalid AFCE witness")


def profile(out, binaries, repeats):
    summary = {}
    for n in [16, 128, 512]:
        inputs = hub(n)
        cap, paths = enumerate_paths(*inputs)
        ordered = dict(sorted(paths.items(), key=lambda item: (-item[1], item[0])))
        raw = json.loads(encode(*inputs))
        raw["request"]["max_states"] = 128
        data = json.dumps(raw)
        (out / f"hub-{n}.json").write_bytes(data.encode())
        runners = [Runner(binary, "profile") for binary in binaries]
        records = [[] for _ in runners]
        reference = None
        try:
            for i in range(repeats + 5):
                # Alternate order so one executable is not always first.
                for j in (range(len(runners)) if i % 2 else reversed(range(len(runners)))):
                    r = runners[j].run(n, data)
                    check_vector(cap, ordered, r["witness"] or {}, r["score"])
                    invariant = [r[key] for key in ("witness", "score", "popped", "generated",
                                                    "pruned", "stop", "peak_queue", "paths_count")]
                    if reference is None:
                        reference = invariant
                    if invariant != reference:
                        raise AssertionError("changed witness or search decisions")
                    if i >= 5:
                        records[j].append(r)
            for binary, runner, rows in zip(binaries, runners, records):
                label = f"{binary.stem}-{n}"
                write(out / f"{label}.json", rows)
                stages = ["parse", "graph", "paths", "search", "output", "total", "roundtrip"]
                stats = {stage: percentiles([row[stage] for row in rows]) for stage in stages}
                stats.update(input_sha256=sha(data.encode()), events=n+1, path_count=n, budget=128,
                             peak_bytes=peak(runner.process), peak_queue=rows[0]["peak_queue"],
                             popped=rows[0]["popped"], stop=rows[0]["stop"],
                             throughput_per_s=1e9*len(rows)/sum(r["total"] for r in rows))
                if rows[0]["bound"] is not None:
                    stats["bound_fraction"] = statistics.median(r["bound"]/r["search"] for r in rows)
                summary[label] = stats
                print(label, "search ns", stats["search"], "total ns", stats["total"],
                      "peak", stats["peak_bytes"], "bound fraction", stats.get("bound_fraction"))
        finally:
            for runner in runners:
                runner.close()
    return summary


def quality(out, binary):
    runner = Runner(binary, "quality")
    groups = {}
    try:
        with (out / "quality.jsonl").open("w") as log:
            for seed in range(100):
                args = case(seed)
                data = encode(*args)
                cap, paths = enumerate_paths(*args)
                oracle = exhaustive(cap, paths)
                mip = highs(cap, paths)
                if (oracle.status != "optimal" or mip.status != "optimal"
                        or oracle.objective != mip.objective):
                    raise AssertionError((seed, oracle, mip))
                result = runner.run(seed, data)
                order = {tuple(ids): q for ids, q in result["paths"]}
                if order != paths or len(order) != len(result["paths"]):
                    raise AssertionError((seed, "eligibility"))
                truth = oracle.objective
                denominator = int(result["denominator"])
                if denominator != 10000 * sum(cap[k] for k in args[1]):
                    raise AssertionError("normalization")
                for row in result["samples"]:
                    score = row["score"]
                    check_vector(cap, order, row["amounts"], score)
                    if score > truth or row["popped"] > row["budget"]:
                        raise AssertionError((seed, row))
                    if row["method"] in ("afce", "fifo", "no_prune"):
                        if (not row["exhausted"] and score != truth) or (
                                row["budget"] == 100000 and row["exhausted"]):
                            raise AssertionError((seed, row, truth))
                    row["gap"] = (truth - score) / denominator
                    groups.setdefault(f'{row["method"]}-{row["budget"]}', []).append(row)
                result.update(input=json.loads(data), seed=seed, input_sha256=sha(data.encode()),
                              optimal=truth, exhaustive=oracle.status, highs=mip.status,
                              highs_upper=mip.upper_bound, highs_time_limit_s=mip.time_limit_s)
                print(json.dumps(result), file=log)
        summary = {}
        for key, rows in groups.items():
            summary[key] = dict(
                matched=sum(r["gap"] == 0 for r in rows), cases=len(rows),
                mean_gap=statistics.mean(r["gap"] for r in rows),
                work=sum(r["popped"] for r in rows),
                limited=sum(r["exhausted"] for r in rows),
                safe_pruned=sum(r["pruned"] for r in rows),
                dropped=sum(r["drops"] for r in rows),
                search_ns=percentiles([t for r in rows for t in r["ns"]]))
        return summary
    finally:
        runner.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["profile", "quality"])
    parser.add_argument("out", type=Path)
    parser.add_argument("binaries", type=Path, nargs="+")
    parser.add_argument("--repeats", type=int, default=101)
    args = parser.parse_args()
    if args.repeats < 1 or (args.mode == "quality" and len(args.binaries) != 1):
        parser.error("positive repetition count and one quality binary required")
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    meta = dict(mode=args.mode, git=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain")),
                rustc=subprocess.check_output(["rustc", "-V"]).decode().strip(), python=sys.version,
                os=platform.platform(), cpu=platform.processor(), logical_cpus=os.cpu_count(),
                ram_bytes=psutil.virtual_memory().total, native_threads=1,
                binaries={b.name: sha(b.read_bytes()) for b in args.binaries},
                timer="nanoseconds", trace=False, currency="INR", unit="integer minor",
                objective="temporal-10000-v1", seed_policy="explicit fixture IDs",
                repetitions=args.repeats if args.mode == "profile" else 7,
                warmups=5 if args.mode == "profile" else 2)
    write(out / "manifest.json", meta)
    summary = (profile(out, args.binaries, args.repeats) if args.mode == "profile"
               else quality(out, args.binaries[0]))
    write(out / "summary.json", summary)


if __name__ == "__main__":
    main()
