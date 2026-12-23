use serde_json::{json, Value};
use stratum_simulator::{execute, Error};
fn schedule() -> Value {
    serde_json::from_str(include_str!("schedule.json")).unwrap()
}

#[test]
fn deterministic_order_and_canonical_rows() {
    let mut s = schedule();
    let a = execute(&s.to_string()).unwrap();
    s["transfers"].as_array_mut().unwrap().reverse();
    assert_eq!(execute(&s.to_string()).unwrap(), a);
    let rows = stratum_data::transactions(a["batch"].to_string().as_bytes()).unwrap();
    assert_eq!(rows[0].source_account_id.as_str(), "A");
    assert!((1000..=1500).contains(&rows[0].amount_minor.minor()));
    assert_eq!(rows[1].amount_minor.minor(), 800);
    assert_ne!(rows[0].transaction_id, rows[1].transaction_id);
    s["configuration"]["seed"] = json!(43);
    let b = execute(&s.to_string()).unwrap();
    assert_ne!(b["batch"][0]["amount_minor"], a["batch"][0]["amount_minor"]);
    assert_ne!(
        b["batch"][0]["transaction_id"],
        a["batch"][0]["transaction_id"]
    );
}

#[test]
fn rejects_invalid_input_before_returning_any_batch() {
    let mut s = schedule();
    s["opening_balances"][0]["amount_minor"] = json!(999);
    assert_eq!(execute(&s.to_string()), Err(Error::InsufficientFunds));
    for (pointer, value) in [
        ("/scenario/synthetic", json!(false)),
        ("/configuration/event_count", json!(3)),
        ("/configuration/scenario_id", json!("wrong")),
        ("/transfers/0/sequence", json!(1)),
        ("/transfers/0/currency", json!("USD")),
        ("/transfers/0/min_minor", json!(900)),
    ] {
        let mut s = schedule();
        *s.pointer_mut(pointer).unwrap() = value;
        assert_eq!(execute(&s.to_string()), Err(Error::Invalid));
    }
    let mut s = schedule();
    s["transfers"][0]["role"] = json!("withheld");
    assert_eq!(execute(&s.to_string()), Err(Error::Invalid));
}

#[test]
fn empty_schedule_is_valid() {
    let mut s = schedule();
    s["transfers"] = json!([]);
    s["configuration"]["event_count"] = json!(0);
    let result = execute(&s.to_string()).unwrap();
    assert_eq!(result["batch"], json!([]));
    assert_eq!(result["result"]["event_count"], 0);
}
