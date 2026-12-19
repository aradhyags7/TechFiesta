//! Execute a supplied synthetic transfer schedule. No scenario or label generation.
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};
use stratum_core::{Amount, Currency, Id, Instant, Version};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Scenario {
    #[serde(rename = "schema_version")]
    _version: Version,
    scenario_id: Id,
    dataset_id: Id,
    synthetic: bool,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Configuration {
    #[serde(rename = "schema_version")]
    _version: Version,
    scenario_id: Id,
    seed: u64,
    event_count: usize,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Opening {
    account_id: Id,
    currency: Currency,
    amount_minor: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Transfer {
    sequence: u64,
    source_account_id: Id,
    destination_account_id: Id,
    currency: Currency,
    min_minor: Amount,
    max_minor: Amount,
    #[serde(deserialize_with = "stratum_core::utc")]
    timestamp: Instant,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Schedule {
    scenario: Scenario,
    configuration: Configuration,
    generator_version: Id,
    opening_balances: Vec<Opening>,
    transfers: Vec<Transfer>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    Invalid,
    InsufficientFunds,
    Overflow,
}

// Separate domains keep public identifiers independent of the amount draw.
fn draw(domain: &str, seed: u64, sequence: u64) -> [u8; 32] {
    let mut hash = Sha256::new();
    hash.update(domain.as_bytes());
    hash.update(seed.to_be_bytes());
    hash.update(sequence.to_be_bytes());
    hash.finalize().into()
}

pub fn execute(input: &str) -> Result<Value, Error> {
    let Schedule {
        scenario,
        configuration,
        generator_version,
        opening_balances,
        mut transfers,
    } = serde_json::from_str(input).map_err(|_| Error::Invalid)?;
    if !scenario.synthetic
        || scenario.scenario_id != configuration.scenario_id
        || configuration.event_count != transfers.len()
    {
        return Err(Error::Invalid);
    }
    let mut balances = HashMap::new();
    for opening in opening_balances {
        if opening.amount_minor > 9_007_199_254_740_991
            || balances
                .insert((opening.account_id, opening.currency), opening.amount_minor)
                .is_some()
        {
            return Err(Error::Invalid);
        }
    }
    let mut seen = HashSet::new();
    for t in &transfers {
        if !seen.insert(t.sequence)
            || t.sequence > 9_007_199_254_740_991
            || t.min_minor.minor() > t.max_minor.minor()
            || t.source_account_id == t.destination_account_id
            || !balances.contains_key(&(t.source_account_id.clone(), t.currency.clone()))
            || !balances.contains_key(&(t.destination_account_id.clone(), t.currency.clone()))
        {
            return Err(Error::Invalid);
        }
    }
    transfers.sort_unstable_by_key(|t| (t.timestamp, t.sequence));
    let seed = configuration.seed;
    let mut batch = Vec::with_capacity(transfers.len());
    let mut source_sequence = serde_json::Map::new();
    for t in transfers {
        let min = t.min_minor.minor();
        let max = t.max_minor.minor();
        let bytes = draw("amount-v1", seed, t.sequence);
        let amount = min + u64::from_be_bytes(bytes[..8].try_into().unwrap()) % (max - min + 1);
        let from = (t.source_account_id, t.currency.clone());
        let to = (t.destination_account_id, t.currency);
        let debit = balances.get_mut(&from).ok_or(Error::Invalid)?;
        *debit = debit.checked_sub(amount).ok_or(Error::InsufficientFunds)?;
        let credit = balances.get_mut(&to).ok_or(Error::Invalid)?;
        *credit = credit.checked_add(amount).ok_or(Error::Overflow)?;
        let id = format!("{:x}", Sha256::digest(draw("event-v1", seed, t.sequence)));
        source_sequence.insert(id.clone(), json!(t.sequence));
        batch.push(json!({
        "schema_version":"1.0.0","dataset_id":scenario.dataset_id.as_str(),"transaction_id":id,
        "source_account_id":from.0.as_str(),"destination_account_id":to.0.as_str(),
        "currency":from.1.as_str(),"amount_minor":amount,
        "timestamp":t.timestamp.format("%Y-%m-%dT%H:%M:%S%.fZ").to_string()
        }));
    }
    Ok(json!({
    "batch":batch,"source_sequence":source_sequence,
    "generator_version":generator_version.as_str(),"kernel_version":"schedule-v1",
    "result":{"schema_version":"1.0.0","scenario_id":scenario.scenario_id.as_str(),
    "dataset_id":scenario.dataset_id.as_str(),"event_count":configuration.event_count,"synthetic":true}
    }))
}
