use stratum_afce::{exact, Error};
use stratum_core::TimeDelta;
use stratum_flow::{Limits, Model};
use stratum_graph::Ledger;

#[test]
fn currency_partitions_share_one_budget() {
    let mut rows = stratum_data::transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap();
    let mut usd = rows.clone();
    for (i, e) in usd.iter_mut().enumerate() {
        e.currency = "USD".to_string().try_into().unwrap();
        e.transaction_id = format!("U{i}").try_into().unwrap();
    }
    rows.extend(usd);
    let s=stratum_data::snapshot(br#"{"schema_version":"1.0.0","snapshot_id":"S1","graph_id":"G1","as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let g=stratum_data::graph(br#"{"schema_version":"1.0.0","graph_id":"G1","account_ids":["A","B","C"],"transaction_ids":["TX-01","TX-02","U0","U1"],"as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let l = Ledger::build(rows[0].dataset_id.clone(), s, g, rows, Default::default()).unwrap();
    let mut r = stratum_data::request(include_bytes!(
        "../../../contracts/examples/requests/afce-request.json"
    ))
    .unwrap();
    r.seed_transaction_ids
        .push("U0".to_string().try_into().unwrap());
    let limits = Limits {
        depth: 2,
        gap: TimeDelta::minutes(10),
        horizon: TimeDelta::minutes(5),
        max_paths: 1,
    };
    assert_eq!(
        Model::new(&l, &r, limits).unwrap_err(),
        stratum_flow::Error::MixedCurrency
    );
    let run = stratum_flow::Run::new(&l, r.clone(), limits).unwrap();
    let results = stratum_afce::exact_run(&run).unwrap();
    for currency in ["INR", "USD"] {
        assert_eq!(results[currency].allocation.audit().source_total, 9_000_000);
    }
    r.max_states = results["INR"].metrics.popped.try_into().unwrap();
    let short = stratum_flow::Run::new(&l, r, limits).unwrap();
    let partial = stratum_afce::anytime(&short, Default::default(), Default::default()).unwrap();
    assert_eq!(partial.stop(), stratum_afce::Stop::StateLimit);
    assert_eq!(partial.explored(), short.request().max_states.get());
    assert_eq!(partial.partitions()["INR"].metrics.popped, 2);
    assert_eq!(partial.partitions()["USD"].metrics.popped, 1);
    let records = partial
        .evidence(l.snapshot().as_of, 5000)
        .unwrap()
        .v1
        .unwrap();
    assert_eq!(records.evidence.len(), 2);
    assert_eq!(records.allocations.len(), 4);
    assert!(matches!(
        stratum_afce::exact_run(&short),
        Err(Error::StateLimit(_))
    ));
}

#[test]
fn canonical_large_amount_and_budget_boundary() {
    let rows = stratum_data::transactions(include_bytes!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap();
    let s=stratum_data::snapshot(br#"{"schema_version":"1.0.0","snapshot_id":"S1","graph_id":"G1","as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let g=stratum_data::graph(br#"{"schema_version":"1.0.0","graph_id":"G1","account_ids":["A","B","C"],"transaction_ids":["TX-01","TX-02"],"as_of":"2026-01-01T10:05:00Z"}"#).unwrap();
    let l = Ledger::build(rows[0].dataset_id.clone(), s, g, rows, Default::default()).unwrap();
    let r = stratum_data::request(include_bytes!(
        "../../../contracts/examples/requests/afce-request.json"
    ))
    .unwrap();
    for (seconds, expected, total) in [(299, 0, 0), (300, 0, 9000000), (600, 45000000000, 9000000)]
    {
        let model = Model::new(
            &l,
            &r,
            Limits {
                depth: 2,
                gap: TimeDelta::seconds(seconds),
                horizon: TimeDelta::minutes(5),
                max_paths: 10,
            },
        )
        .unwrap();
        let answer = exact(&model, r.max_states.get()).unwrap();
        assert_eq!(answer.allocation.numerator(), expected);
        assert_eq!(answer.allocation.audit().source_total, total);
        let pops = answer.metrics.popped;
        assert!(matches!(exact(&model, pops - 1), Err(Error::StateLimit(_))));
        let replay = exact(&model, pops).unwrap();
        assert_eq!(answer.metrics, replay.metrics);
        assert_eq!(answer.allocation.amounts(), replay.allocation.amounts());
    }
}
