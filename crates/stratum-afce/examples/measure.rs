//! Release-only JSON-lines runner for trusted synthetic benchmark fixtures.
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{self, BufRead},
    time::Instant,
};
use stratum_afce::{
    measurement::{search, take_bound_ns, Sample},
    Metrics, Policy,
};
use stratum_core::{Graph, Id, Request, Snapshot, TimeDelta, Transaction};
use stratum_flow::{Limits, Model};
use stratum_graph::Ledger;

#[derive(Deserialize)]
struct Input {
    rows: Vec<Transaction>,
    sequence: HashMap<Id, u64>,
    snapshot: Snapshot,
    graph: Graph,
    request: Request,
    depth: usize,
    gap: i64,
    horizon: i64,
}

fn once(input: &str) -> Value {
    let start = Instant::now();
    let v: Input = serde_json::from_str(input).unwrap();
    let parsed = Instant::now();
    let ledger = Ledger::build(
        v.rows[0].dataset_id.clone(),
        v.snapshot,
        v.graph,
        v.rows,
        v.sequence,
    )
    .unwrap();
    let built = Instant::now();
    let limits = Limits {
        depth: v.depth,
        gap: TimeDelta::seconds(v.gap),
        horizon: TimeDelta::seconds(v.horizon),
        max_paths: 100_000,
    };
    let run = stratum_flow::Run::new(&ledger, v.request, limits).unwrap();
    let ready = Instant::now();
    let report = stratum_afce::anytime(&run, Policy::default(), Default::default()).unwrap();
    let searched = Instant::now();
    let result = report
        .evidence(ledger.snapshot().as_of, 5000)
        .unwrap()
        .v1
        .unwrap();
    let bytes = serde_json::to_vec(&json!([
        result.result,
        result.metrics,
        result.allocations,
        result.evidence
    ]))
    .unwrap();
    std::hint::black_box(&bytes);
    let end = Instant::now();
    let p = &report.partitions()["INR"];
    json!({
    "parse":(parsed-start).as_nanos(),"graph":(built-parsed).as_nanos(),
    "paths":(ready-built).as_nanos(),"search":(searched-ready).as_nanos(),
    "output":(end-searched).as_nanos(),"total":(end-start).as_nanos(),
    "bound":take_bound_ns(),"popped":p.metrics.popped,"peak_queue":p.metrics.peak_frontier,
    "paths_count":run.models()["INR"].paths().len(),
    "score":p.hypotheses.first().map_or(0,|a|a.numerator()),
    "pruned":p.metrics.pruned,"generated":p.metrics.generated,
    "stop":report.stop().code(),"witness":p.hypotheses.first().map(|h|h.amounts())
    })
}

fn baseline<'a>(model: &'a Model<'_>, method: &str, budget: u64, seed: u64) -> Sample<'a> {
    let mut indices: Vec<_> = (0..model.paths().len()).collect();
    if method == "sample" {
        // Fisher-Yates with reproducible SplitMix64 draws and multiply-high indexing.
        let mut state = seed;
        for i in (1..indices.len()).rev() {
            state = state.wrapping_add(0x9e3779b97f4a7c15);
            let mut z = state;
            z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
            z ^= z >> 31;
            indices.swap(i, ((u128::from(z) * (i as u128 + 1)) >> 64) as usize);
        }
    }
    if method == "depth2" {
        indices.retain(|&i| model.paths()[i].events.len() == 2)
    }
    let mut allocation = model.empty();
    let mut metrics = Metrics::default();
    let exhausted = indices.len() as u64 > budget;
    for i in indices.into_iter().take(budget as usize) {
        let x = allocation.available(i).unwrap();
        allocation.commit(i, x).unwrap();
        metrics.popped += 1;
    }
    Sample {
        allocation,
        metrics,
        exhausted,
    }
}

fn quality(input: &str, seed: u64) -> Value {
    let v: Input = serde_json::from_str(input).unwrap();
    let ledger = Ledger::build(
        v.rows[0].dataset_id.clone(),
        v.snapshot,
        v.graph,
        v.rows,
        v.sequence,
    )
    .unwrap();
    let model = Model::new(
        &ledger,
        &v.request,
        Limits {
            depth: v.depth,
            gap: TimeDelta::seconds(v.gap),
            horizon: TimeDelta::seconds(v.horizon),
            max_paths: 1000,
        },
    )
    .unwrap();
    let mut results = vec![];
    for method in [
        "afce", "fifo", "no_prune", "beam1", "beam4", "greedy", "sample", "depth2",
    ] {
        for budget in [1, 4, 8, 32, 100000] {
            let mut times = vec![];
            let mut result = None;
            for iteration in 0..9 {
                let start = Instant::now();
                let sample = match method {
                    "greedy" | "sample" | "depth2" => baseline(&model, method, budget, seed),
                    _ => {
                        let width = match method {
                            "beam1" => 1,
                            "beam4" => 4,
                            _ => 0,
                        };
                        search(
                            &model,
                            Policy {
                                width: std::num::NonZeroUsize::new(width),
                                ..Default::default()
                            },
                            budget,
                            method == "fifo",
                            method != "no_prune",
                        )
                        .unwrap()
                    }
                };
                let elapsed = start.elapsed().as_nanos();
                if iteration >= 2 {
                    times.push(elapsed)
                }
                result = Some(sample);
            }
            let s = result.unwrap();
            results.push(
                json!({"method":method,"budget":budget,"ns":times,"popped":s.metrics.popped,
 "pruned":s.metrics.pruned,"drops":s.metrics.heuristic_dropped,"peak_queue":s.metrics.peak_frontier,
 "exhausted":s.exhausted,"score":s.allocation.numerator(),"amounts":s.allocation.amounts()}),
            );
        }
    }
    let paths: Vec<_> = model
        .paths()
        .iter()
        .map(|p| {
            (
                p.events.iter().map(Id::as_str).collect::<Vec<_>>(),
                p.reward,
            )
        })
        .collect();
    json!({"paths":paths,"denominator":model.denominator().to_string(),"samples":results})
}

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let (key, input) = line.split_once('\t').unwrap();
        let out = match mode.as_str() {
            "profile" => once(input),
            "quality" => quality(input, key.parse().unwrap()),
            _ => panic!("expected profile or quality"),
        };
        println!("{out}");
    }
}
