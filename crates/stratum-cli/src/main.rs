mod commands;
use serde_json::json;
use std::process::ExitCode;

fn main() -> ExitCode {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    if args.len() != 1 || args[0] != "afce" {
        eprintln!("Usage: stratum-cli afce < job.json");
        return ExitCode::from(2);
    }
    match commands::afce() {
        Ok(result) => {
            println!("{result}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{}", json!({"error":error.code()}));
            ExitCode::FAILURE
        }
    }
}
