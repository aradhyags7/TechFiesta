use stratum_core::{Graph, Id, Snapshot, TimeDelta, Transaction};
use stratum_data::{graph, snapshot, transactions};
use stratum_graph::{BuildError::*, Direction::*, Ledger};

fn id(value: &str) -> Id {
    value.to_owned().try_into().unwrap()
}

#[test]
fn indexed_windows_match_full_scan() {
    let (s, mut g, mut rows) = fixture();
    let start = rows[0].timestamp;
    for i in 0..100 {
        let mut row = rows[i % 2].clone();
        row.transaction_id = id(&format!("extra-{i}"));
        row.timestamp = start + TimeDelta::seconds(((i * 37) % 7) as i64);
        g.transaction_ids.push(row.transaction_id.clone());
        rows.push(row);
    }
    rows.rotate_left(35);
    let ledger = build((s, g, rows), &[]).unwrap();
    assert!(ledger
        .events()
        .windows(2)
        .all(|pair| pair[0].timestamp <= pair[1].timestamp));
    for i in -1..9 {
        for j in -1..9 {
            let from = start + TimeDelta::seconds(i);
            let to = start + TimeDelta::seconds(j);
            for direction in [Incoming, Outgoing] {
                let actual = ledger
                    .window("B", direction, from, to)
                    .unwrap()
                    .collect::<Vec<_>>();
                let expected = ledger
                    .events()
                    .iter()
                    .filter(|e| {
                        let endpoint = match direction {
                            Incoming => &e.destination_account_id,
                            Outgoing => &e.source_account_id,
                        };
                        endpoint.as_str() == "B" && (from..=to).contains(&e.timestamp)
                    })
                    .collect::<Vec<_>>();
                assert_eq!(actual, expected);
            }
        }
    }
}
fn fixture() -> (Snapshot, Graph, Vec<Transaction>) {
    let rows = transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap();
    let s=snapshot(br#"{"schema_version":"1.0.0","snapshot_id":"S1","graph_id":"G1","as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let g=graph(br#"{"schema_version":"1.0.0","graph_id":"G1","account_ids":["A","B","C"],"transaction_ids":["TX-01","TX-02"],"as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    (s, g, rows)
}

fn build(
    (s, g, r): (Snapshot, Graph, Vec<Transaction>),
    seq: &[(&str, u64)],
) -> Result<Ledger, stratum_graph::BuildError> {
    Ledger::build(
        id("synthetic-01"),
        s,
        g,
        r,
        seq.iter().map(|(k, v)| (id(k), *v)).collect(),
    )
}

#[test]
fn empty_snapshot_distinguishes_isolated_from_unknown() {
    let (s, mut g, _) = fixture();
    g.transaction_ids.clear();
    let ledger = build((s, g, vec![]), &[]).unwrap();
    let t = ledger.snapshot().as_of;
    assert!(ledger.events().is_empty());
    assert_eq!(ledger.window("A", Incoming, t, t).unwrap().count(), 0);
    assert!(ledger.window("unknown", Outgoing, t, t).is_none());
}

#[test]
fn inclusive_window_and_capacity() {
    let l = build(fixture(), &[]).unwrap();
    assert_eq!(l.snapshot().snapshot_id, id("S1"));
    assert_eq!(l.dataset_id().as_str(), "synthetic-01");
    let a = l.event("TX-01").unwrap();
    let b = l.event("TX-02").unwrap();
    assert_eq!(
        l.window("B", Incoming, a.timestamp, a.timestamp)
            .unwrap()
            .collect::<Vec<_>>(),
        vec![a]
    );
    assert_eq!(
        l.window("B", Outgoing, a.timestamp, b.timestamp)
            .unwrap()
            .collect::<Vec<_>>(),
        vec![b]
    );
    assert_eq!(
        l.window("B", Incoming, b.timestamp, a.timestamp)
            .unwrap()
            .count(),
        0
    );
    assert!(l.window("X", Outgoing, a.timestamp, b.timestamp).is_none());
    assert_eq!(
        l.successors("TX-01", TimeDelta::seconds(299))
            .unwrap()
            .count(),
        0
    );
    let next = l
        .successors("TX-01", TimeDelta::seconds(300))
        .unwrap()
        .next()
        .unwrap();
    assert_eq!(next, b);
    assert_eq!(
        a.amount_minor.minor().min(next.amount_minor.minor()),
        9_000_000
    );
    assert!(l.successors("missing", TimeDelta::zero()).is_none());
}

#[test]
fn parallel_transfers_survive_permutation_and_replay() {
    let (s, mut g, mut r) = fixture();
    let mut parallel = r[0].clone();
    parallel.transaction_id = id("P");
    g.transaction_ids.push(id("P"));
    r.push(parallel);
    r.push(r[0].clone());
    r.reverse();
    let l = build((s, g, r), &[]).unwrap();
    assert_eq!(l.events().len(), 3);
    let t = l.events()[0].timestamp;
    let ids = l
        .window("B", Incoming, t, t)
        .unwrap()
        .map(|e| e.transaction_id.as_str())
        .collect::<Vec<_>>();
    assert_eq!(ids, ["P", "TX-01"]);
}

#[test]
fn order_requires_two_comparable_sequences() {
    for (seq, n) in [
        (vec![], 0),
        (vec![("TX-01", 1)], 0),
        (vec![("TX-02", 2)], 0),
        (vec![("TX-01", 2), ("TX-02", 2)], 0),
        (vec![("TX-01", 3), ("TX-02", 2)], 0),
        (vec![("TX-01", 1), ("TX-02", 2)], 1),
    ] {
        let (s, g, mut r) = fixture();
        r[1].timestamp = r[0].timestamp;
        let l = build((s, g, r), &seq).unwrap();
        assert_eq!(l.successors("TX-01", TimeDelta::zero()).unwrap().count(), n);
    }
}

#[test]
fn cycles_allowed_but_currencies_are_isolated() {
    for (currency, n) in [("INR", 1), ("USD", 0)] {
        let (s, g, mut r) = fixture();
        r[1].destination_account_id = id("A");
        r[1].currency = currency.to_owned().try_into().unwrap();
        let l = build((s, g, r), &[]).unwrap();
        assert_eq!(
            l.successors("TX-01", TimeDelta::minutes(5))
                .unwrap()
                .count(),
            n
        );
        assert_eq!(
            l.successors("TX-02", TimeDelta::minutes(5))
                .unwrap()
                .count(),
            0
        );
    }
}

#[test]
fn reject_inconsistent_views() {
    let mut f = fixture();
    f.0.graph_id = id("other");
    assert_eq!(build(f, &[]).unwrap_err(), SnapshotMismatch);
    let mut f = fixture();
    f.1.as_of += TimeDelta::seconds(1);
    assert_eq!(build(f, &[]).unwrap_err(), SnapshotMismatch);
    let mut f = fixture();
    f.2[1].timestamp += TimeDelta::nanoseconds(1);
    assert_eq!(build(f, &[]).unwrap_err(), AfterCutoff(id("TX-02")));
    let mut f = fixture();
    f.2[0].dataset_id = id("other");
    assert_eq!(build(f, &[]).unwrap_err(), WrongDataset(id("TX-01")));
    let mut f = fixture();
    f.1.account_ids.pop();
    assert_eq!(build(f, &[]).unwrap_err(), UnknownAccount(id("C")));
    let mut f = fixture();
    f.1.transaction_ids.pop();
    assert_eq!(build(f, &[]).unwrap_err(), UnexpectedEvent(id("TX-02")));
    let mut f = fixture();
    f.1.transaction_ids.push(id("TX-01"));
    assert_eq!(build(f, &[]).unwrap_err(), DuplicateMember(id("TX-01")));
    let mut f = fixture();
    f.2.pop();
    assert_eq!(build(f, &[]).unwrap_err(), MissingEvent(id("TX-02")));
    let mut f = fixture();
    let mut other = f.2[0].clone();
    other.amount_minor = 1_u64.try_into().unwrap();
    f.2.push(other);
    assert_eq!(build(f, &[]).unwrap_err(), ConflictingEvent(id("TX-01")));
    assert_eq!(
        build(fixture(), &[("unknown", 1)]).unwrap_err(),
        UnknownSequenceKey(id("unknown"))
    );
}
