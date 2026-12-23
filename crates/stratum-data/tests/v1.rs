use stratum_data::transactions;

#[test]
fn validate_seed_request() {
    use stratum_data::request;
    let input = include_str!("../../../contracts/examples/requests/afce-request.json");
    let r = request(input.as_bytes()).unwrap();
    assert_eq!(r.seed_transaction_ids[0].as_str(), "TX-01");
    assert_eq!(r.max_states.get(), 100);
    for invalid in [
        input.replace("100", "0"),
        input.replace("\"TX-01\"", ""),
        input.replace("\"TX-01\"", "\"TX-01\",\"TX-01\""),
        input.replace("ring_id", "unexpected"),
    ] {
        assert!(request(invalid.as_bytes()).is_err());
    }
}
const VALID: &str = include_str!("../../../contracts/examples/valid/transaction.json");
const INVALID: &str = include_str!("../../../contracts/examples/invalid/transaction.json");

#[test]
fn canonical_examples_and_limits() {
    let row = &transactions(format!("[{VALID}]").as_bytes()).unwrap()[0];
    assert_eq!(row.amount_minor.minor(), 10_000_000);
    assert_eq!(row.currency.as_str(), "INR");
    assert!(transactions(format!("[{INVALID}]").as_bytes()).is_err());
    for value in ["0", "-1", "1.1", "9007199254740992", "null"] {
        assert!(
            transactions(format!("[{}]", VALID.replace("10000000", value)).as_bytes()).is_err(),
            "{value}"
        );
    }
    for value in ["1", "9007199254740991"] {
        assert!(transactions(format!("[{}]", VALID.replace("10000000", value)).as_bytes()).is_ok());
    }
}

#[test]
fn closed_records_and_utc() {
    for (from, to) in [
        ("TX-01", ""),
        ("INR", "inr"),
        ("INR", "IN"),
        ("1.0.0", "2.0.0"),
        ("Z", "+00:00"),
        ("Z", ".1234567891Z"),
        ("01-01T", "02-30T"),
        ("{", r#"{"sequence":1,"#),
        ("{", r#"{"channel":null,"#),
        ("{", r#"{"channel":"","#),
        ("transaction_id", "missing"),
    ] {
        assert!(
            transactions(format!("[{}]", VALID.replace(from, to)).as_bytes()).is_err(),
            "{to}"
        );
    }
    let data = VALID
        .replace("Z", ".123Z")
        .replace("{", r#"{"channel":"wire","#);
    let rows = transactions(format!("[{data}]").as_bytes()).unwrap();
    assert_eq!(rows[0].channel.as_ref().unwrap().as_str(), "wire");
    assert_eq!(rows[0].timestamp.timestamp_subsec_millis(), 123);
}
