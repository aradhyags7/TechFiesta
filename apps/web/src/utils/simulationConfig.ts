/**
 * Checks the Lab form against simulation/configuration before anything is
 * sent. The rules mirror contracts/schemas/v1/simulation/configuration.schema.json;
 * tests/unit/lab.test.tsx fails if they drift apart.
 */
import type { SimulationConfiguration } from "@/api/generated/contracts";

export const SIMULATION_CONFIG_RULES = {
  scenario_id: { type: "string", minLength: 1 },
  seed: { type: "integer", minimum: 0 },
  event_count: { type: "integer", minimum: 0 },
} as const;

/** What the inputs hold: text, exactly as typed. */
export interface SimulationForm {
  scenario_id: string;
  seed: string;
  event_count: string;
}

export type SimulationFormErrors = Partial<Record<keyof SimulationForm, string>>;

export type Checked = { ok: true; configuration: SimulationConfiguration } | { ok: false; errors: SimulationFormErrors };

/** A whole number of at least `min`, or the message to show. */
function integerAtLeast(raw: string, min: number): number | string {
  const text = raw.trim();
  if (text === "") return "Required.";
  if (!/^-?\d+$/.test(text)) return "Must be a whole number.";
  const n = Number(text);
  // JSON allows any integer; a browser can only send these exactly.
  if (!Number.isSafeInteger(n)) return "Too large to send exactly.";
  if (n < min) return `Must be ${min} or more.`;
  return n;
}

export function checkSimulationForm(form: SimulationForm): Checked {
  const errors: SimulationFormErrors = {};
  if (form.scenario_id.length < SIMULATION_CONFIG_RULES.scenario_id.minLength) {
    errors.scenario_id = `Required: at least ${SIMULATION_CONFIG_RULES.scenario_id.minLength} character.`;
  }
  const seed = integerAtLeast(form.seed, SIMULATION_CONFIG_RULES.seed.minimum);
  if (typeof seed === "string") errors.seed = seed;
  const eventCount = integerAtLeast(form.event_count, SIMULATION_CONFIG_RULES.event_count.minimum);
  if (typeof eventCount === "string") errors.event_count = eventCount;
  if (Object.keys(errors).length > 0 || typeof seed === "string" || typeof eventCount === "string") return { ok: false, errors };
  return { ok: true, configuration: { schema_version: "1.0.0", scenario_id: form.scenario_id, seed, event_count: eventCount } };
}
