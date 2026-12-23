use std::{num::NonZeroUsize, sync::atomic::AtomicBool, time::Instant};
use stratum_afce::{anytime, evidence::EvidenceError, Controls, Policy, Stop};
use stratum_core::{Request, TimeDelta};
use stratum_flow::{Limits, Run};
use stratum_graph::Ledger;

fn fixture() -> (Ledger, Request, Limits) {
    let mut rows = stratum_data::transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap();
    rows[0].amount_minor = 10u64.try_into().unwrap();
    rows[1].amount_minor = 6u64.try_into().unwrap();
    let mut other = rows[1].clone();
    other.transaction_id = "TX-03".to_owned().try_into().unwrap();
    other.amount_minor = 7u64.try_into().unwrap();
    other.timestamp += TimeDelta::minutes(1);
    rows.push(other);
    let s=stratum_data::snapshot(br#"{"schema_version":"1.0.0","snapshot_id":"S1","graph_id":"G1","as_of":"2026-01-01T10:06:00Z"}"#).unwrap();
    let g=stratum_data::graph(br#"{"schema_version":"1.0.0","graph_id":"G1","account_ids":["A","B","C"],"transaction_ids":["TX-01","TX-02","TX-03"],"as_of":"2026-01-01T10:06:00Z"}"#).unwrap();
    let ledger = Ledger::build(rows[0].dataset_id.clone(), s, g, rows, Default::default()).unwrap();
    let r = stratum_data::request(include_bytes!(
        "../../../contracts/examples/requests/afce-request.json"
    ))
    .unwrap();
    (
        ledger,
        r,
        Limits {
            depth: 2,
            gap: TimeDelta::minutes(10),
            horizon: TimeDelta::minutes(10),
            max_paths: 2,
        },
    )
}

#[test]
fn limits_keep_verified_incumbent_and_separate_drop_counts() {
    let (l, mut r, limits) = fixture();
    r.max_states = 1.try_into().unwrap();
    let run = Run::new(&l, r, limits).unwrap();
    let report = anytime(&run, Policy::default(), Controls::default()).unwrap();
    let part = &report.partitions()["INR"];
    assert_eq!(report.stop(), Stop::StateLimit);
    assert_eq!(report.explored(), 1);
    assert_eq!(part.hypotheses[0].numerator(), 30000);
    assert!(part.upper.unwrap() >= 46000);
    assert_eq!(part.pending, 2);
    let records = report
        .evidence(l.snapshot().as_of, 5000)
        .unwrap()
        .v1
        .unwrap();
    assert_eq!(records.result["budget_exhausted"], true);
    assert_eq!(records.metrics["explored"], 1);
    let narrow = anytime(
        &run,
        Policy {
            width: NonZeroUsize::new(1),
            ..Policy::default()
        },
        Controls::default(),
    )
    .unwrap();
    let p = &narrow.partitions()["INR"];
    assert_eq!(p.metrics.heuristic_dropped, 1);
    assert_eq!(p.metrics.pruned, 0);
    assert_eq!(p.metrics.peak_frontier, 1);
    assert_eq!(p.upper, None);
    assert!(!narrow.certified());
    assert!(narrow
        .evidence(l.snapshot().as_of, 5000)
        .unwrap()
        .v1
        .is_none());
}

#[test]
fn interrupts_never_masquerade_as_complete() {
    let (l, r, limits) = fixture();
    let run = Run::new(&l, r, limits).unwrap();
    let flag = AtomicBool::new(true);
    for (controls, stop) in [
        (
            Controls {
                cancel: Some(&flag),
                deadline: None,
            },
            Stop::Cancelled,
        ),
        (
            Controls {
                cancel: None,
                deadline: Some(Instant::now()),
            },
            Stop::Deadline,
        ),
    ] {
        let report = anytime(&run, Policy::default(), controls).unwrap();
        assert_eq!(report.stop(), stop);
        assert_eq!(report.explored(), 0);
        assert!(!report.certified());
        assert!(report
            .evidence(l.snapshot().as_of, 5000)
            .unwrap()
            .v1
            .is_none());
    }
}

#[test]
fn evidence_resolves_to_snapshot_and_excludes_alternative_totals() {
    let (l, r, limits) = fixture();
    let run = Run::new(&l, r, limits).unwrap();
    let report = anytime(
        &run,
        Policy {
            keep: 4.try_into().unwrap(),
            width: None,
        },
        Controls::default(),
    )
    .unwrap();
    assert!(report.certified());
    let at = l.snapshot().as_of;
    assert_eq!(
        report.evidence(at, 10001).unwrap_err(),
        EvidenceError::Threshold
    );
    assert_eq!(
        report
            .evidence(at - TimeDelta::seconds(1), 5000)
            .unwrap_err(),
        EvidenceError::BeforeSnapshot
    );
    let bundle = report.evidence(at, 5000).unwrap();
    assert!(bundle.leads.len() >= 2);
    let lead = &bundle.leads[0];
    assert_eq!(lead.source_minor, 10);
    assert_eq!(lead.paths.len(), 2);
    assert_eq!(bundle.leads[1].representative_id, lead.hypothesis_id);
    assert_ne!(bundle.leads[1].hypothesis_id, lead.hypothesis_id);
    let records = bundle.v1.unwrap();
    assert_eq!(records.allocations.len(), 3);
    assert_eq!(records.evidence.len(), 1);
    assert_eq!(
        records.evidence[0]["transaction_ids"],
        serde_json::json!(["TX-01", "TX-02", "TX-03"])
    );
    assert_eq!(records.evidence[0]["observed_at"], "2026-01-01T10:06:00Z");
    assert_eq!(
        records.result["evidence_ids"][0],
        records.evidence[0]["evidence_id"]
    );
    for (i, row) in records.allocations.iter().enumerate() {
        let event = l.event(row["transaction_id"].as_str().unwrap()).unwrap();
        assert_eq!(row["currency"], event.currency.as_str());
        assert_eq!(row["amount_minor"], [10, 6, 4][i]);
        assert_eq!(row["allocation_id"], records.result["allocation_ids"][i]);
        assert_eq!(row["run_id"], records.result["run_id"]);
    }
    assert_eq!(
        records.result,
        report.evidence(at, 5000).unwrap().v1.unwrap().result
    );
}

#[test]
fn empty_universe_returns_no_fabricated_evidence() {
    let (l, r, mut limits) = fixture();
    limits.depth = 2;
    limits.gap = TimeDelta::seconds(1);
    let run = Run::new(&l, r, limits).unwrap();
    let report = anytime(&run, Policy::default(), Controls::default()).unwrap();
    assert!(report.certified());
    let records = report
        .evidence(l.snapshot().as_of, 5000)
        .unwrap()
        .v1
        .unwrap();
    assert!(records.allocations.is_empty() && records.evidence.is_empty());
    assert_eq!(records.result["budget_exhausted"], false);
}
