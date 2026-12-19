//! Test-only batch adapter. Expects local synthetic JSON lines from compare.py.
use serde_json::{json, Value};
use std::io::{self, BufRead};
use stratum_core::TimeDelta;
use stratum_flow::{Limits, Model};
use stratum_graph::Ledger;

fn main() {
    for line in io::stdin().lock().lines() {
        let v: Value = serde_json::from_str(&line.unwrap()).unwrap();
        let rows = stratum_data::transactions(v["rows"].to_string().as_bytes()).unwrap();
        let sequence = serde_json::from_value(v["sequence"].clone()).unwrap();
        let ledger = Ledger::build(
            rows[0].dataset_id.clone(),
            serde_json::from_value(v["snapshot"].clone()).unwrap(),
            serde_json::from_value(v["graph"].clone()).unwrap(),
            rows,
            sequence,
        )
        .unwrap();
        let req = stratum_data::request(v["request"].to_string().as_bytes()).unwrap();
        let limits = Limits {
            depth: v["depth"].as_u64().unwrap() as usize,
            gap: TimeDelta::seconds(v["gap"].as_i64().unwrap()),
            horizon: TimeDelta::seconds(v["horizon"].as_i64().unwrap()),
            max_paths: 1000,
        };
        let model = Model::new(&ledger, &req, limits).unwrap();
        let optimum = stratum_afce::exact(&model, req.max_states.get()).unwrap();
        let paths = model
            .paths()
            .iter()
            .enumerate()
            .map(|(i, p)| {
                let ids = p.events.iter().map(|k| k.as_str()).collect::<Vec<_>>();
                json!([
                    ids,
                    p.reward,
                    optimum.allocation.amounts().get(&i).copied().unwrap_or(0)
                ])
            })
            .collect::<Vec<_>>();
        println!(
            "{}",
            json!({"paths":paths,"score":optimum.allocation.numerator(),"popped":optimum.metrics.popped})
        );
    }
}
