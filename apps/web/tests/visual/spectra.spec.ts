/** Spectra in a real browser: the role overlay, the legend's counts and the selectable unknown role. */
import { expect, test } from "@playwright/test";

test("the unknown role is visible and selectable from the keyboard", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  await page.goto("/spectra?case_id=CASE-001");
  await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
  const legend = page.getByRole("table", { name: "Roles in ring SYN-C1 by snapshot" });
  const inspector = page.getByRole("complementary", { name: "Context inspector" });

  const unknown = legend.getByRole("button", { name: "Select role Unknown" });
  await expect(unknown.locator("xpath=ancestor::tr")).toHaveText("?UnknownUnavailable11");
  await unknown.focus();
  await page.keyboard.press("Enter");
  await expect(unknown).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("Showing the role Unknown: A.")).toBeVisible();
  await expect(inspector.getByRole("button", { name: "Account A · confidence 0.20" })).toBeVisible();

  await page.getByRole("button", { name: "Table", exact: true }).click();
  const a = page.getByRole("table", { name: "Accounts and roles" }).getByRole("row", { name: /^A / });
  await expect(a).toContainText("? Unknown");
  await expect(page.getByRole("table", { name: "Accounts and roles" }).getByRole("row", { name: /^Y3 / })).toContainText("— No role supplied");
  expect(problems).toEqual([]);
});
