import type { DataSource } from "./source";
import { mockSource } from "./mockSource";

/**
 * Active data source. Swap to the HTTP source once the API is published.
 * Keep this the only place that decides fixture vs live.
 */
let active: DataSource = mockSource;

export const getSource = (): DataSource => active;
export const setSource = (source: DataSource) => {
  active = source;
};
