"""Read-only check of a two-transfer AFCE evidence record against an AMLSim extract."""
import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3


def check(db, ledger, snapshot, prefix):
    if len(prefix) < 8 or any(c not in "0123456789abcdef" for c in prefix):
        raise ValueError("expected at least eight lowercase hex digits")
    matches = db.execute("""
        SELECT e.dataset_id, e.currency, e.evidence_id, e.transaction_ids_json,
               s.as_of, r.evidence_ids_json, r.allocation_ids_json, e.run_id
        FROM evidence_records e
        JOIN snapshots s USING (dataset_id, snapshot_id, currency)
        JOIN afce_results r USING (dataset_id, snapshot_id, currency, run_id)
        WHERE e.snapshot_id=? AND e.evidence_source='afce_evidence'
          AND substr(e.evidence_id,1,?)=?
    """, (snapshot, len(prefix), prefix)).fetchall()
    if len(matches) != 1:
        raise ValueError("missing or ambiguous evidence prefix for snapshot")
    dataset, currency, evidence, raw, cutoff, refs, allocation_ids, run = matches[0]
    ids = json.loads(raw)
    if (json.loads(refs) != [evidence] or len(ids) != 2 or len(set(ids)) != 2
            or len(json.loads(allocation_ids)) != 2 or len(set(json.loads(allocation_ids))) != 2):
        raise ValueError("expected one evidence record with two allocations and two events")

    def rows():
        with ledger.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["dataset_id"] == dataset and row["timestamp"] <= cutoff:
                    yield row

    pair = sorted((r for r in rows() if r["transaction_id"] in ids), key=lambda r: r["timestamp"])
    if len(pair) != 2 or {r["transaction_id"] for r in pair} != set(ids):
        raise ValueError("missing or duplicate visible transfer")
    first, last = pair
    if any(r["currency"] != currency or type(r["amount_minor"]) is not int
           or not 0 < r["amount_minor"] < 2**53 for r in pair):
        raise ValueError("invalid capacity or currency")
    if first["destination_account_id"] != last["source_account_id"]:
        raise ValueError("disconnected endpoints")

    def day(row):
        return datetime.strptime(row["timestamp"], "%Y-%m-%dT00:00:00Z")

    start = day(first)
    days = (day(last) - start).days
    if days not in (1, 2):
        raise ValueError("unordered tie or outside the two-day window")
    counts = {1: 0, 2: 0}
    for row in rows():
        if row["currency"] == currency and row["source_account_id"] == first["destination_account_id"]:
            delay = (day(row) - start).days
            if delay in counts:
                counts[delay] += 1
    return dict(run_id=run, evidence_id=evidence, ordered_ids=[r["transaction_id"] for r in pair],
                days=days, reward=(2-days)*5000, currency=currency,
                capacity_minor=min(r["amount_minor"] for r in pair),
                next_day_exits=counts[1], second_day_exits=counts[2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("transactions", type=Path)
    parser.add_argument("--snapshot", default="amlsim-24k-2017-02-11")
    parser.add_argument("--prefix", default="8eec749d")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        print(json.dumps(check(db, args.transactions, args.snapshot, args.prefix), indent=2))
