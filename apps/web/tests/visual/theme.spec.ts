/**
 * Light and dark theme: the system setting, the toggle, and the choice surviving a
 * reload.
 */
import { expect, test } from "@playwright/test";

const VIEW = "/investigations";
const LIGHT_CANVAS = "rgb(234, 231, 223)"; // light --color-canvas (ivory)
const DARK_CANVAS = "rgb(23, 28, 32)"; // dark --color-canvas (graphite)

test("starts from the system setting", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto(VIEW);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("body")).toHaveCSS("background-color", DARK_CANVAS);

  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light"); // no choice made yet, so it follows
  await expect(page.locator("body")).toHaveCSS("background-color", LIGHT_CANVAS);
});

test("the toggle switches the theme and the choice survives a reload", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto(VIEW);
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page.locator("body")).toHaveCSS("background-color", LIGHT_CANVAS);

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page.getByRole("button", { name: "Switch to dark theme" })).toBeVisible();
  // A saved choice wins over the system setting.
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test.describe("below 1280px", () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test("the toggle is in the nav drawer", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await page.goto(VIEW);
    await expect(page.getByRole("button", { name: "Switch to dark theme" })).toHaveCount(0);
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("button", { name: "Switch to dark theme" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.locator("body")).toHaveCSS("background-color", DARK_CANVAS);
  });
});
