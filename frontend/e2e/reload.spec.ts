import { expect, test } from "@playwright/test";
import { SLOW_VACANCY } from "./test-data.ts";

test("a reload loses neither the typed text nor a running extraction", async ({ page }) => {
  await page.goto("/");
  const text = page.getByLabel("Vacancy text");
  await text.fill(SLOW_VACANCY);
  await page.reload();
  await expect(text).toHaveValue(SLOW_VACANCY);

  // The extraction itself, not the vacancy that is stored before it.
  const extracting = page.waitForRequest((request) => request.url().endsWith("/requirements/extract"));
  await page.getByRole("button", { name: "Extract requirements" }).click();
  await extracting;
  await page.reload();
  await expect(page.getByRole("button", { name: "Extracting requirements" })).toBeVisible();

  await expect(page).toHaveURL(/\/requirements$/);
  const critical = page.getByRole("region", { name: "Critical" });
  await expect(critical.getByRole("article", { name: "Python" })).toBeVisible();
});
