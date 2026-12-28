# intelligence to backend

Attach roles and exposure to accounts in the same snapshot. Separate observed transfers from inferred similarities. Preserve unknown classifications.

## Proposed 1.1.0 exchange records

Review with the intelligence producer, worker/API owner, and workstation owner before serving 1.1.0. Select the declared schema version. An existing 1.0.0 consumer needs a 1.0.0 record that omits these extensions.

In [fingerprint](../schemas/v1.1/intelligence/fingerprint.schema.json), metadata follows vector order with exactly one descriptor per vector entry when present. Verify the order and length against the descriptor layout at the producer and consumer. Bounds describe raw values. A null bound means unbounded. The optional raw value uses the descriptor unit. A null value means the descriptor could not be measured, and an omitted value means the record only supplies metadata. Never infer availability from a zero in the numeric vector. For previously stored rows, only supply raw values when measurement availability is known or can be recomputed from the pinned snapshot.

This synthetic two-position fixture shows an unavailable measurement and a measured zero.

```json
{
  "schema_version": "1.1.0",
  "dataset_id": "synthetic-dataset-1",
  "ring_id": "synthetic-ring-1",
  "snapshot_id": "synthetic-snapshot-1",
  "run_id": "synthetic-run-1",
  "currency": "INR",
  "budget_exhausted": false,
  "as_of": "2026-01-01T12:00:00Z",
  "descriptor_version": "fixture-1",
  "vector": [
    0,
    0
  ],
  "descriptors": [
    {
      "name": "mean_holding_seconds",
      "unit": "seconds",
      "min": 0,
      "max": null,
      "value": null
    },
    {
      "name": "two_cycle_count",
      "unit": "count",
      "min": 0,
      "max": null,
      "value": 0
    }
  ]
}
```

A string value such as "unavailable" is invalid. Metadata-only records can omit the value key.

In [bystander-assessment](../schemas/v1.1/intelligence/bystander-assessment.schema.json), outlook is preliminary and review remains required. Each reason and uncertainty has a producer-defined code and display text. Preserve the account, run, currency and evidence association. An absent explanation or an empty list means no entries were supplied for that field.

```json
{
  "schema_version": "1.1.0",
  "account_id": "synthetic-account-1",
  "run_id": "synthetic-run-1",
  "evidence_ids": [
    "synthetic-evidence-1"
  ],
  "exposure_minor": 100,
  "currency": "INR",
  "review_required": true,
  "outlook": "uncertain",
  "reasons": [
    {
      "code": "attributed_inflow",
      "text": "Attributed inflow was 100 of 200 minor units."
    }
  ],
  "uncertainties": [
    {
      "code": "forwarding_unknown",
      "text": "No verified forwarding links. Forwarding is unknown."
    }
  ]
}
```

The outlook, reasons and uncertainties can all be absent. A reason with an unlisted code or missing text is invalid. Codes under reasons and uncertainties are specific to their respective field.
