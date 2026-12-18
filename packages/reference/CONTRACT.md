# Reference solvers contract

## Receives
Bounded instances with explicit constraints and objective.

## Provides
Feasibility, objective value and solver status.

## Acceptance
Keep OR-Tools and HiGHS comparisons independent of AFCE. Report timeouts separately from infeasibility.

Use contracts/ for shared field definitions. Include a representative example and an invalid or missing-data case with any proposed contract change.
