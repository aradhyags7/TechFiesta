"""A6 matched job batches and a separate controlled seed-coverage check."""
import json
from pathlib import Path
import platform
import subprocess
import sys
import psutil

from run import case, encode, enumerate_paths, git, peak, percentiles, sha, write
from stratum_reference.handoff import check_leads


def fixture(index, single=False):
    rows, seeds, depth, gap, horizon = case(index)
    if single:
        seeds = seeds[:1]
    data = json.loads(encode(rows, seeds, depth, gap, horizon))
    data["request"].update(run_id=f"batch-{index}-{len(seeds)}", max_states=8)
    snapshot = data["snapshot"]
    snapshot["snapshot_id"] = data["request"]["snapshot_id"] = f"S-{index}"
    candidate = dict(schema_version="1.0.0", ring_id="C", snapshot_id=snapshot["snapshot_id"],
                     account_ids=["A", "B"], score=0.5)
    manifest = dict(dataset_id="synthetic", graph=data["graph"], snapshot=snapshot,
                    source_sequence=data["sequence"])
    config = dict(candidate=candidate, depth=depth, gap_seconds=gap, horizon_seconds=horizon,
                  max_paths=1000, observed_at=snapshot["as_of"], overlap_bps=5000)
    return dict(batch=data["rows"], manifest=manifest, config=config, request=data["request"])


def measure(binary, out):
    out.mkdir(parents=True, exist_ok=False)
    jobs = [fixture(i) for i in range(100)]
    jobs += [fixture(i, True) for i in range(100) if len(case(i)[1]) > 1]
    raw = "".join(json.dumps(j) + "\n" for j in jobs).encode()
    (out / "jobs.jsonl").write_bytes(raw)
    with (out / "jobs.jsonl").open("rb") as inputs:
        with subprocess.Popen([binary.resolve()], stdin=inputs, stdout=subprocess.PIPE) as proc:
            worker = psutil.Process(proc.pid)
            first = proc.stdout.read(1)
            memory = peak(worker)
            payload = first + proc.stdout.read()
            if proc.wait():
                raise RuntimeError("batch benchmark failed")
    data = json.loads(payload)
    (out / "results.json").write_bytes(payload)
    covered = {}
    for job, result in zip(jobs, data["results"], strict=True):
        request = job["request"]
        key = request["run_id"]
        rows, _, depth, gap, horizon = case(int(key.split("-")[1]))
        seeds = request["seed_transaction_ids"]
        cap, paths = enumerate_paths(rows, seeds, depth, gap, horizon)
        if result["manifest"]["context"]["run_id"] != key:
            raise ValueError("batch order mismatch")
        count = check_leads(result, cap, paths, 10000 * sum(cap[k] for k in seeds))
        covered[key] = bool(count)
    paired = [i for i in range(100) if len(case(i)[1]) > 1]
    report = dict(jobs=len(jobs), git=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain")),
                  binary=sha(binary.read_bytes()), inputs=sha(raw), os=platform.platform(),
                  cpu=platform.processor(), logical_cpus=psutil.cpu_count(), peak_bytes=memory,
                  rustc=subprocess.check_output(["rustc", "--version"], text=True).strip(),
                  paired=len(paired), warmups=5, repeats=21, max_states=8)
    for n in (1, 2):
        report[f"witnesses_{n}_seeds"] = sum(covered[f"batch-{i}-{n}"] for i in paired)
    for n in (1, 4):
        times = [s["ns"] for s in data["samples"] if s["threads"] == n]
        if len(times) != 21:
            raise ValueError("incomplete samples")
        report[f"threads_{n}"] = dict(batch_ns=percentiles(times),
                                     jobs_per_s=len(jobs)*len(times)*1e9/sum(times))
    write(out / "summary.json", report)
    print(report)


if __name__ == "__main__":
    measure(Path(sys.argv[1]), Path(sys.argv[2]))
