"""Check one synthetic currency partition using independently enumerated paths."""
from collections import Counter
from hashlib import sha256
import json

from . import verify


def _hash(*parts):
    return sha256(json.dumps(parts, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def check_leads(response, cap, paths, denominator):
    manifest = response["manifest"]
    ctx = manifest["context"]
    part, = manifest["partitions"]
    run, currency = ctx["run_id"], part["currency"]
    if (part["eligible_paths"] != len(paths) or int(part["denominator"]) != denominator
            or ctx["eligibility"] != "seed-boundary-v1"):
        raise ValueError("partition mismatch")
    previous = denominator
    seen = set()
    leads = manifest["leads"]
    for rank, lead in enumerate(leads, 1):
        amounts = {tuple(p): x for p, x in lead["paths"]}
        if (not amounts or len(amounts) != len(lead["paths"]) or amounts.keys() - paths.keys()
                or any(x <= 0 for x in amounts.values())):
            raise ValueError("invalid path")
        score = verify(cap, paths, [amounts.get(p, 0) for p in paths])
        if score > previous or (rank == 1 and score != int(part["best"])):
            raise ValueError("objective mismatch")
        previous = score
        used, injected, ended, arcs = (Counter() for _ in range(4))
        for path, x in amounts.items():
            injected[path[0]] += x
            ended[path[-1]] += x
            for key in path:
                used[key] += x
            for pair in zip(path, path[1:]):
                arcs[pair] += x
        source = sum(amounts.values())
        support = dict(currency=currency, rank=rank, numerator=str(score),
                       unresolved_seed_minor=str(denominator // 10000 - source),
                       events=[dict(transaction_id=k, observed_minor=cap[k],
                                    residual_minor=cap[k]-used[k], injected_minor=injected[k],
                                    terminated_minor=ended[k]) for k in sorted(used)],
                       transitions=[{"from": a, "to": b, "amount_minor": arcs[a, b]}
                                    for a, b in sorted(arcs)])
        if lead["support"] != support or lead["source_minor"] != str(source):
            raise ValueError("unsupported attribution")
        hid = _hash("hypothesis-v1", ctx["dataset_id"], ctx["snapshot_id"], run,
                    currency, sorted(amounts.items()))
        if hid in seen or lead["hypothesis_id"] != hid:
            raise ValueError("hypothesis identity")
        seen.add(hid)
        allocations = [dict(schema_version="1.0.0", transaction_id=k, run_id=run,
                            amount_minor=used[k], currency=currency,
                            allocation_id=_hash("allocation-v1", hid, k, used[k]))
                       for k in sorted(used)]
        evidence = dict(schema_version="1.0.0", transaction_ids=sorted(used), run_id=run,
                        observed_at=ctx["observed_at"],
                        evidence_id=_hash("evidence-v1", hid, sorted(used), ctx["observed_at"]))
        if lead["allocations"] != allocations or lead["evidence"] != evidence:
            raise ValueError("broken evidence link")
    if not leads and int(part["best"]):
        raise ValueError("missing witness")
    wire = response["v1"]
    if wire is not None:
        winners = leads[:1]
        if (wire["allocations"] != [a for w in winners for a in w["allocations"]]
                or wire["evidence"] != [w["evidence"] for w in winners]):
            raise ValueError("winner projection mismatch")
    return len(leads)
