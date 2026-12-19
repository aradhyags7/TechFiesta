use stratum_core::{Graph, Id, Request, Snapshot, TimeDelta, Version};
use stratum_flow::{Error, Limits, Model};
use stratum_graph::Ledger;

fn id(s: &str) -> Id {
    s.to_owned().try_into().unwrap()
}
fn limits() -> Limits {
    Limits {
        depth: 4,
        gap: TimeDelta::minutes(10),
        horizon: TimeDelta::minutes(20),
        max_paths: 100,
    }
}
fn fixture() -> (Ledger, Request) {
    let template = stratum_data::transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap()
    .remove(0);
    let start = template.timestamp;
    let rows = [
        ("A", "B", 100000),
        ("B", "C", 49000),
        ("B", "D", 48000),
        ("C", "E", 47500),
        ("D", "E", 47000),
        ("E", "F", 94000),
    ]
    .into_iter()
    .enumerate()
    .map(|(i, (src, dst, amount))| {
        let mut e = template.clone();
        e.transaction_id = id(&format!("TX{}", i + 1));
        e.source_account_id = id(src);
        e.destination_account_id = id(dst);
        e.amount_minor = u64::try_from(amount).unwrap().try_into().unwrap();
        e.timestamp = start + TimeDelta::minutes(i as i64);
        e
    })
    .collect::<Vec<_>>();
    let request = stratum_data::request(include_bytes!(
        "../../../contracts/examples/requests/afce-request.json"
    ))
    .unwrap();
    let as_of = start + TimeDelta::minutes(5);
    let graph = Graph {
        schema_version: Version::V1,
        graph_id: id("G"),
        account_ids: ["A", "B", "C", "D", "E", "F"].map(id).to_vec(),
        transaction_ids: rows.iter().map(|e| e.transaction_id.clone()).collect(),
        as_of,
    };
    let snapshot = Snapshot {
        schema_version: Version::V1,
        snapshot_id: id("S1"),
        graph_id: id("G"),
        as_of,
    };
    (
        Ledger::build(
            template.dataset_id,
            snapshot,
            graph,
            rows,
            Default::default(),
        )
        .unwrap(),
        Request {
            seed_transaction_ids: vec![id("TX1")],
            ..request
        },
    )
}
#[test]
fn split_merge_conservation_and_atomic_failure() {
    let (l, r) = fixture();
    let m = Model::new(&l, &r, limits()).unwrap();
    let path = |branch: &str, len: usize| {
        m.paths()
            .iter()
            .position(|p| p.events.len() == len && p.events[1] == id(branch))
            .unwrap()
    };
    let mut a = m.empty();
    a.commit(path("TX2", 3), 47500).unwrap();
    a.commit(path("TX3", 3), 47000).unwrap();
    let audit = a.audit();
    assert_eq!(audit.source_total, 94500);
    for (i, residual) in [5500, 1500, 1000, 0, 0].into_iter().enumerate() {
        assert_eq!(
            audit.events[&id(&format!("TX{}", i + 1))].residual,
            residual
        );
    }
    let mut b = m.empty();
    b.commit(path("TX2", 4), 47500).unwrap();
    let before = b.clone();
    assert_eq!(b.commit(path("TX3", 4), 47000), Err(Error::Capacity));
    assert_eq!(before.amounts(), b.amounts());
    assert_eq!(before.numerator(), b.numerator());
    assert_eq!(before.audit().events, b.audit().events);
    b.commit(path("TX3", 4), 46500).unwrap();
    let merged = b.audit();
    assert_eq!(merged.events[&id("TX6")].terminated, 94000);
    for (event, v) in &merged.events {
        let mut incoming = v.injected;
        let mut outgoing = v.terminated;
        for ((from, to), amount) in &merged.transitions {
            if from == event {
                outgoing += amount
            }
            if to == event {
                incoming += amount
            }
        }
        assert_eq!((incoming, outgoing), (v.used, v.used));
    }
    assert_eq!(a.residual(&id("TX6")), Some(94000));
    assert_eq!(l.event("TX1").unwrap().amount_minor.minor(), 100000);
    assert_eq!(b.commit(usize::MAX, 0), Err(Error::UnknownPath));
}
#[test]
fn designated_seed_can_end_a_path_but_cannot_relay_it() {
    let (l, mut r) = fixture();
    r.seed_transaction_ids.push(id("TX2"));
    let m = Model::new(&l, &r, limits()).unwrap();
    let has = |ids: &[&str]| {
        m.paths()
            .iter()
            .any(|p| p.events.iter().map(Id::as_str).eq(ids.iter().copied()))
    };
    assert!(has(&["TX1", "TX2"]));
    assert!(has(&["TX2", "TX4", "TX6"]));
    assert!(has(&["TX1", "TX3", "TX5"]));
    assert!(!has(&["TX1", "TX2", "TX4"]));
}

#[test]
fn validate_scope_and_inclusive_limits() {
    let (l, mut r) = fixture();
    let mut config = limits();
    config.max_paths = 1;
    assert_eq!(Model::new(&l, &r, config).unwrap_err(), Error::PathLimit);
    config = limits();
    config.depth = 2;
    assert_eq!(Model::new(&l, &r, config).unwrap().paths().len(), 2);
    config.horizon = TimeDelta::minutes(1);
    let m = Model::new(&l, &r, config).unwrap();
    assert_eq!(m.paths().len(), 1);
    assert_eq!(m.paths()[0].reward, 9000);
    r.seed_transaction_ids.push(id("TX1"));
    assert_eq!(Model::new(&l, &r, config).unwrap_err(), Error::Seeds);
    r.seed_transaction_ids = vec![id("unknown")];
    assert_eq!(
        Model::new(&l, &r, config).unwrap_err(),
        Error::UnknownSeed(id("unknown"))
    );
    r.snapshot_id = id("wrong");
    assert_eq!(Model::new(&l, &r, config).unwrap_err(), Error::Snapshot);
}
