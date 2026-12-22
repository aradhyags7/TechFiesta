/**
 * Route-level tests wait for lazy views and the fixture's 120 ms delays. On a busy
 * machine that took longer than Testing Library's 1 s default, so findBy and
 * waitFor get 3 s. Passing tests still continue as soon as their condition holds.
 */
import { configure } from "@testing-library/react";

configure({ asyncUtilTimeout: 3000 });
