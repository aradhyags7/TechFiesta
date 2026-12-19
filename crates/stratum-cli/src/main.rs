mod commands;
use serde_json::json;
use std::process::ExitCode;

fn main() -> ExitCode {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    if args.len() != 1 || (args[0] != "afce" && args[0] != "prism") {
        eprintln!("Usage: stratum-cli <afce|prism> < job.json");
        return ExitCode::from(2);
    }
    match commands::run(args[0] == "prism") {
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
