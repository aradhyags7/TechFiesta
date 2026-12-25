mod commands;
use serde_json::json;
use std::fmt::Write;
use std::process::ExitCode;

// The worker reads pipes in text mode, which can use a legacy Windows
// code page. Escape only the wire JSON, after native hashes are computed.
fn wire_json(value: serde_json::Value) -> String {
    let json = value.to_string();
    if json.is_ascii() {
        return json;
    }
    let mut wire = String::with_capacity(json.len());
    for unit in json.encode_utf16() {
        if unit < 128 {
            wire.push(unit as u8 as char);
        } else {
            write!(wire, "\\u{unit:04x}").expect("writing into a String");
        }
    }
    wire
}

fn main() -> ExitCode {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    let command = args.first().and_then(|arg| arg.to_str());
    if args.len() != 1 || !matches!(command, Some("afce" | "prism" | "simulate")) {
        eprintln!("Usage: stratum-cli <afce|prism|simulate> < job.json");
        return ExitCode::from(2);
    }
    match commands::run(command.unwrap()) {
        Ok(result) => {
            println!("{}", wire_json(result));
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{}", json!({"error":error.code()}));
            ExitCode::FAILURE
        }
    }
}

#[test]
fn pipe_json_preserves_unicode_keys_values_and_literal_escapes() {
    let original = json!({"₹": ["नमस्ते", "🧭", r"\u1234"]});
    let wire = wire_json(original.clone());
    assert!(wire.is_ascii());
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&wire).unwrap(),
        original
    );
}
