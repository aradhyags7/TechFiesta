use super::*;
use stratum_core::{Graph, Id, Snapshot, TimeDelta, Version};
use stratum_flow::Limits;
use stratum_graph::Ledger;

fn id(s: &str) -> Id {
    s.to_string().try_into().unwrap()
}

// Check every bounded cursor interval against all feasible completions.
fn check(a: Allocation<'_>, i: usize) -> u128 {
    if i == a.model().paths().len() {
        return a.numerator();
    }
    let mut optimum = 0;
    for x in 0..=a.available(i).unwrap() {
        let mut child = a.clone();
        child.commit(i, x).unwrap();
        optimum = optimum.max(check(child, i + 1));
        assert!(bound(&a, i, x) >= optimum);
    }
    optimum
}

#[test]
fn every_interval_is_admissible_and_pruning_preserves_the_optimum() {
    let template = stratum_data::transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap()
    .remove(0);
    for seed in 0..24 {
        let rows = [
            ("A", "B"),
            ("B", "C"),
            ("B", "D"),
            ("C", "E"),
            ("D", "E"),
            ("E", "F"),
        ]
        .into_iter()
        .enumerate()
        .map(|(i, (s, d))| {
            let mut e = template.clone();
            e.source_account_id = id(s);
            e.destination_account_id = id(d);
            e.transaction_id = id(&i.to_string());
            e.amount_minor = (1 + (seed + i as u64 * 7) % 3).try_into().unwrap();
            e.timestamp += TimeDelta::seconds(i as i64 + (seed % 4) as i64 * (i > 1) as i64);
            e
        })
        .collect::<Vec<_>>();
        let as_of = rows.last().unwrap().timestamp;
        let g = Graph {
            schema_version: Version::V1,
            graph_id: id("G"),
            account_ids: ["A", "B", "C", "D", "E", "F"].map(id).to_vec(),
            transaction_ids: rows.iter().map(|e| e.transaction_id.clone()).collect(),
            as_of,
        };
        let s = Snapshot {
            schema_version: Version::V1,
            snapshot_id: id("S1"),
            graph_id: id("G"),
            as_of,
        };
        let ledger =
            Ledger::build(template.dataset_id.clone(), s, g, rows, Default::default()).unwrap();
        let mut r = stratum_data::request(include_bytes!(
            "../../../contracts/examples/requests/afce-request.json"
        ))
        .unwrap();
        r.seed_transaction_ids = vec![id("0"), id("1")];
        let model = Model::new(
            &ledger,
            &r,
            Limits {
                gap: TimeDelta::seconds(6),
                horizon: TimeDelta::seconds(12),
                depth: 4,
                max_paths: 20,
            },
        )
        .unwrap();
        let truth = check(model.empty(), 0);
        let on = exact(&model, 100000).unwrap();
        let off = search(&model, 100000, false).unwrap();
        assert_eq!(truth, on.allocation.numerator());
        assert_eq!(truth, off.allocation.numerator());
        assert!(on.metrics.pruned > 0);
        assert!(on.metrics.popped <= off.metrics.popped);
    }
}
