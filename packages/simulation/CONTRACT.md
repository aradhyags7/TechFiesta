# Scenario design contract

## Receives
Scenario, version and random seed.

## Provides
Synthetic events and a separate ground-truth file.

## Acceptance
Never expose planted labels to the detection pipeline. Native acceleration belongs in crates/stratum-simulator.

Use contracts/ for shared field definitions. Include a representative example and an invalid or missing-data case with any proposed contract change.
