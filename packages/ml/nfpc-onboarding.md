# NFPC Phase 1 intake for ML

## Handoff from data preparation

| Input | What ML needs |
|---|---|
| Approved extract and manifest | Dataset identifier and version, how the roughly 24K-account sample was selected, counts, observation range, file hashes, and a local or access-controlled location. Record which fields are approved for modelling. |
| Accounts and observed transfers | Stable dataset-scoped account and transaction IDs. Map source and destination to canonical accounts where verified. Report unresolved counterparties separately. Supply UTC event timestamps, availability timestamps when known, and currency with integer minor-unit amounts. |
| Account metadata | Opening timestamps and their availability if supported. Otherwise `account_age_days` stays missing. Provide a point-in-time roster to retain accounts without transfers. Describe identity link provenance and availability when links are supplied. |
| Label dictionary and sidecar | Account-level target definition, source-to-status mapping, provenance, applicable snapshot or outcome window, and label availability time. Map to confirmed positive, confirmed negative, unknown, or disputed. A missing label has no supervised target. |
| Cutoffs and coverage | Train, validation, and test snapshot cutoffs and label-freeze dates, plus counts and missingness by cohort. Agree on the review budget before running the locked comparison. |

Data preparation owns the source-to-canonical mapping. Keep the raw extract, label sidecar, and run artifacts outside Git. The ML handoff uses the [shared interface](../../contracts/interfaces/data-to-ml.md) and the internal label sidecar already exercised by the synthetic fixture. Confirm timestamp precision, availability assumptions, and account resolution before building the graph. If any counterparties cannot be resolved, record the coverage and limit graph claims to the supported edges.

## ML preflight

1. Match each graph and feature batch to its dataset and snapshot cutoff. Verify that the feature order is `account-features-v1` and currency treatment is consistent with the batch.
2. Build the chronological split with labels supplied separately. The builder rejects unmatched or conflicting labels and selects only label versions available before each cohort freezes.
3. Run `summarize_split_coverage(split)` from `stratum_ml.evaluation.preflight`. Review unique accounts, per-cohort row and snapshot counts, each label status, and missing counts for each feature. `has_both_classes` is a coverage check. Check sample sizes and positive counts before drawing benchmark conclusions.
4. Record the approved extract version, label mapping and split boundaries with the coverage report before fitting either model.

The coverage check is exercised on the [synthetic chronological fixture](tests/test_preflight.py). Real NFPC validation begins when the approved inputs are available.
