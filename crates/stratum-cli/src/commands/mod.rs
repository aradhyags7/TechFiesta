use std::io::{self, Read};
use stratum_native::{process_job, Failure};

pub fn run(command: &str) -> Result<serde_json::Value, Failure> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| Failure::Envelope)?;
    match command {
        "prism" => stratum_native::process_prism(&input),
        "simulate" => stratum_native::simulate(&input),
        "afce" => process_job(&input),
        _ => Err(Failure::Envelope),
    }
}
