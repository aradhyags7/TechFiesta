//! Independent synthetic jobs only. Parallelism never splits one allocation.
use rayon::prelude::*;
use serde_json::{json, Value};
use std::io::{self, BufRead};
use std::time::Instant;

fn run(input: &String) -> Value {
    let mut result = stratum_native::process_job(input).expect("valid synthetic job");
    result["v1"]["metrics"]
        .as_object_mut()
        .unwrap()
        .remove("elapsed_ms")
        .unwrap();
    result
}

fn main() {
    let jobs: Vec<String> = io::stdin().lock().lines().map(Result::unwrap).collect();
    assert!(!jobs.is_empty());
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(4)
        .build()
        .unwrap();
    let expected: Vec<_> = jobs.iter().map(run).collect();
    let mut samples = Vec::new();
    for i in 0..26 {
        for parallel in [i % 2 == 0, i % 2 != 0] {
            let start = Instant::now();
            let responses: Vec<_> = if parallel {
                pool.install(|| jobs.par_iter().map(run).collect())
            } else {
                jobs.iter().map(run).collect()
            };
            let ns = start.elapsed().as_nanos();
            assert_eq!(responses, expected);
            if i >= 5 {
                samples.push(json!({"threads":if parallel {4} else {1},"ns":ns}));
            }
        }
    }
    println!("{}", json!({"samples":samples,"results":expected}));
}
