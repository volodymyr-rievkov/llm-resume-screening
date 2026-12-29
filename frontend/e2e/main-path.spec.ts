import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { LAST_QUOTE, STRONG_RESUME, textFile, VACANCY, WEAK_RESUME } from "./test-data.ts";

test("from a vacancy file to ranked candidates, a marked quote and the CSV", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Vacancy file").setInputFiles(textFile("vacancy.txt", VACANCY));
  await page.getByRole("button", { name: "Extract requirements" }).click();

  const card = (column: string, name: string) =>
    page.getByRole("region", { name: column }).getByRole("article", { name, exact: true });
  await expect(card("Critical", "Python")).toBeVisible();
  await expect(card("Must have", "Docker")).toBeVisible();
  await expect(card("Must have", "Git")).toBeVisible();
  await expect(card("Nice to have", "Kubernetes")).toBeVisible();

  await page.getByRole("button", { name: "To resumes" }).click();
  await page
    .getByLabel("Resume files")
    .setInputFiles([textFile("cv_strong.txt", STRONG_RESUME), textFile("cv_weak.txt", WEAK_RESUME)]);
  await page.getByRole("button", { name: "Evaluate 2 resumes" }).click();

  const candidate = (group: string, name: string) =>
    page.getByRole("region", { name: group }).getByRole("button", { name });
  await expect(candidate("Not met", "cv_weak.txt")).toBeVisible();
  await candidate("All critical met", "cv_strong.txt").click();

  const panel = page.getByRole("dialog");
  await expect(panel.getByText("Score 100.00, rank 1, all critical met")).toBeVisible();
  await panel.getByRole("button", { name: LAST_QUOTE }).click();
  const mark = panel.getByTestId("resume-text").locator("mark");
  await expect(mark).toHaveText(LAST_QUOTE);
  await expect(mark).toBeInViewport();
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();

  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download CSV" }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toMatch(/^vacancy_results_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}\.csv$/);
  const csv = await readFile(await download.path(), "utf8");
  expect(csv).toContain("cv_strong.txt");
  expect(csv).toContain("cv_weak.txt");
});
