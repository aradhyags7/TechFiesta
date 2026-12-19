//! JSON adapter for already normalized v1 data.
use stratum_core::{Graph, Snapshot, Transaction};
pub fn transactions(bytes: &[u8]) -> serde_json::Result<Vec<Transaction>> {
    serde_json::from_slice(bytes)
}
pub fn graph(bytes: &[u8]) -> serde_json::Result<Graph> {
    serde_json::from_slice(bytes)
}
pub fn snapshot(bytes: &[u8]) -> serde_json::Result<Snapshot> {
    serde_json::from_slice(bytes)
}
