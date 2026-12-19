use std::io::{self, Read};
use stratum_native::{process_job, Failure};

pub fn run(prism: bool) -> Result<serde_json::Value, Failure> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| Failure::Envelope)?;
    if prism {
        stratum_native::process_prism(&input)
    } else {
        process_job(&input)
    }
}
