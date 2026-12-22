use serde_json::{json, Value};
use stratum_afce::anytime;
use stratum_core::{Id, TimeDelta};
use stratum_flow::{Limits, Run};
use stratum_graph::Ledger;
use stratum_prism::{Request, Scenario};

fn fixture() -> (Ledger, stratum_core::Request, Limits) {
    let mut rows = stratum_data::transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap();
    let mut second = rows.clone();
    for (i, e) in second.iter_mut().enumerate() {
        e.transaction_id = format!("U{i}").try_into().unwrap();
        e.source_account_id = ["D", "E"][i].to_string().try_into().unwrap();
        e.destination_account_id = ["E", "F"][i].to_string().try_into().unwrap();
    }
    rows.extend(second);
    let s=stratum_data::snapshot(br#"{"schema_version":"1.0.0","snapshot_id":"S1","graph_id":"G1","as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let g=stratum_data::graph(br#"{"schema_version":"1.0.0","graph_id":"G1","account_ids":["A","B","C","D","E","F","X"],"transaction_ids":["TX-01","TX-02","U0","U1"],"as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let ledger = Ledger::build(rows[0].dataset_id.clone(), s, g, rows, Default::default()).unwrap();
    let mut r = stratum_data::request(include_bytes!(
        "../../../contracts/examples/requests/afce-request.json"
    ))
    .unwrap();
    r.seed_transaction_ids
        .push(Id::try_from("U0".to_owned()).unwrap());
    (
        ledger,
        r,
        Limits {
            depth: 3,
            gap: TimeDelta::minutes(10),
            horizon: TimeDelta::minutes(10),
            max_paths: 4,
        },
    )
}
fn request(ids: Value) -> Request {
    serde_json::from_value(json!({"schema_version":"1.0.0","scenario_id":"P","run_id":"R1","excluded_account_ids":ids})).unwrap()
}

#[test]
fn exclusions_preserve_original_normalization_and_scope() {
    let (l, r, c) = fixture();
    let run = Run::new(&l, r, c).unwrap();
    let base = anytime(&run, Default::default(), Default::default()).unwrap();
    assert!(base.certified());
    for (ids, count, remaining) in [
        (json!(["B"]), 2, 9000000),
        (json!(["X"]), 0, 18000000),
        (json!(["A", "D"]), 2, 0),
        (json!(["C", "F"]), 2, 0),
    ] {
        let scenario = Scenario::new(&run, request(ids), "fixture").unwrap();
        let sim = anytime(scenario.run(), Default::default(), Default::default()).unwrap();
        let report = scenario.compare(&base, &sim).unwrap();
        let diff = &report["comparisons"][0];
        assert_eq!(report["excluded_event_count"], count);
        assert_eq!(diff["denominator"], "200000000000");
        assert_eq!(diff["baseline_source_minor"], "18000000");
        assert_eq!(diff["simulated_source_minor"], remaining.to_string());
        assert_eq!(diff["certified_comparison"], true);
        assert_ne!(report["result"]["simulated_run_id"], "R1");
        assert_eq!(l.events().len(), 4);
        assert_eq!(run.models()["INR"].paths().len(), 2);
    }
}

#[test]
fn reject_cross_scenario_comparisons() {
    let (l, r, c) = fixture();
    let run = Run::new(&l, r, c).unwrap();
    let a = Scenario::new(&run, request(json!(["A"])), "fixture").unwrap();
    let b = Scenario::new(&run, request(json!(["D"])), "fixture").unwrap();
    let base = anytime(&run, Default::default(), Default::default()).unwrap();
    let wrong = anytime(b.run(), Default::default(), Default::default()).unwrap();
    assert_eq!(
        a.compare(&base, &wrong),
        Err(stratum_prism::Error::Incomparable)
    );
}
