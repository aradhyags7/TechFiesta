mod commands;
use serde_json::json;
use std::process::ExitCode;

fn main() -> ExitCode {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    let command = args.first().and_then(|arg| arg.to_str());
    if args.len() != 1 || !matches!(command, Some("afce" | "prism" | "simulate")) {
        eprintln!("Usage: stratum-cli <afce|prism|simulate> < job.json");
        return ExitCode::from(2);
    }
    match commands::run(command.unwrap()) {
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
