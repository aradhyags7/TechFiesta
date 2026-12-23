/**
 * Route-level tests wait for lazy views and the fixture's 120 ms delays. On a busy
 * machine that took longer than Testing Library's 1 s default, so findBy and
 * waitFor get 3 s. Passing tests still continue as soon as their condition holds.
 *
 * A route test makes several such waits in a row, so the whole test gets 15 s,
 * as the Prism and Lab tests already had. With the full suite in parallel, some
 * took just over Vitest's 5 s default while each passed alone. Every step still
 * waits for a condition; this only stops a slow but progressing test being cut off.
 */
import { configure } from "@testing-library/react";
import { vi } from "vitest";

configure({ asyncUtilTimeout: 3000 });
vi.setConfig({ testTimeout: 15_000 });
