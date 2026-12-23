/**
 * Runs once the test server answers: checks it is this app (apps/web), by the
 * marker in index.html. Another project's server on the port fails the run here,
 * before any test, instead of being tested by mistake.
 */
import type { FullConfig } from "@playwright/test";

const MARKER = '<meta name="stratum-app" content="ft04-workstation"';

export default async function globalSetup(config: FullConfig) {
  const base = config.projects[0]?.use.baseURL;
  if (!base) throw new Error("No baseURL in playwright.config.ts.");
  const html = await fetch(base).then(
    (r) => r.text(),
    (e: unknown) => {
      throw new Error(`Nothing answered at ${base}: ${String(e)}`);
    },
  );
  if (!html.includes(MARKER)) {
    throw new Error(
      `The server at ${base} is not the STRATUM workstation (apps/web): its page has no ${MARKER}>. ` +
        "Another project's server may be on this port. Stop it, or pick another port with STRATUM_E2E_PORT.",
    );
  }
}
