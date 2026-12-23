/** The end of a replay in a real browser: the clock runs on from the last transfer to the last snapshot. */
import { expect, test } from "@playwright/test";

test("Play runs on to the last snapshot, then stops, with no extra event", async ({ page }) => {
  const log: string[] = [];
  page.on("console", (m) => m.text().startsWith("[replay]") && log.push(`${m.type()} ${m.text()}`));
  await page.goto("/afce?case_id=CASE-001");
  await expect(page.getByTestId("flow-diagram")).toBeVisible({ timeout: 15_000 });
  const runStatus = page.getByRole("region", { name: "Run status" });

  await page.getByLabel("Speed").selectOption("2"); // the 10:40 run then shows for 1.5 s, long enough to check
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  await expect(page.getByText(/^No AFCE run up to/)).toBeVisible();
  await expect(runStatus).toContainText(/run_id\s*SYN-R-002/, { timeout: 15_000 }); // S2, 10:40
  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("as-of: 11:00:00 UTC")).toBeVisible();
  await expect(page.getByText("events: 17")).toBeVisible(); // the 17 transfers, nothing for the gap
  await expect(runStatus).toContainText(/run_id\s*R-001/); // the 11:00 run, without a click
  await expect(page.getByRole("button", { name: "Run live demo", exact: true })).toBeDisabled();
  expect(log.filter((l) => l.startsWith("warning"))).toEqual([]);
});
