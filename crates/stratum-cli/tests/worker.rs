use serde_json::{json, Value};
use std::io::Write;
use std::process::{Command, Stdio};

fn job() -> Value {
    serde_json::from_str(include_str!("job.json")).unwrap()
}

#[test]
fn example_follows_contract_and_crosses_ring_boundary() {
    let j = job();
    let rows: Value = serde_json::from_str(include_str!(
        "../../../contracts/fixtures/minimal/transactions.json"
    ))
    .unwrap();
    let request: Value = serde_json::from_str(include_str!(
        "../../../contracts/examples/requests/afce-request.json"
    ))
    .unwrap();
    assert_eq!(j["batch"], rows);
    assert_eq!(j["request"], request);
    let result = stratum_native::process_job(&j.to_string()).unwrap();
    assert_eq!(result["v1"]["allocations"][1]["amount_minor"], 9000000);
    assert_eq!(
        result["manifest"]["leads"][0]["paths"],
        json!([[["TX-01", "TX-02"], 9000000]])
    );
    assert_eq!(result["manifest"]["context"]["candidate_score"], 0.82);
    assert_eq!(result["manifest"]["lineage_ring_ids"], json!({"S1":"C1"}));
    assert!(result["v1"]["result"].get("lineage_ring_ids").is_none());
}

#[test]
fn cli_never_emits_success_for_invalid_input() {
    let mut child = Command::new(env!("CARGO_BIN_EXE_stratum-cli"))
        .arg("afce")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(b"{}").unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(!output.status.success());
    assert!(output.stdout.is_empty());
    assert_eq!(
        serde_json::from_slice::<Value>(&output.stderr).unwrap(),
        json!({"error":"invalid_job"})
    );
}

#[test]
fn ambiguous_keys_and_unapproved_inputs_fail_closed() {
    let raw = include_str!("job.json");
    let repeated = raw.replacen(
        "\"manifest\": {",
        r#""manifest": {"source_sequence":{"TX-01":1,"TX-01":2},"#,
        1,
    );
    assert_eq!(
        stratum_native::process_job(&repeated).unwrap_err().code(),
        "invalid_manifest"
    );
    let mut j = job();
    j["ground_truth"] = json!([]);
    assert_eq!(
        stratum_native::process_job(&j.to_string())
            .unwrap_err()
            .code(),
        "invalid_job"
    );
    j = job();
    j["config"]["candidate"]["seed_transaction_ids"] = json!(["TX-01"]);
    assert_eq!(
        stratum_native::process_job(&j.to_string())
            .unwrap_err()
            .code(),
        "invalid_config"
    );
}
