import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import { VACANCY } from "./test-data.ts";

/** A session with extracted requirements, without going through the first step. */
async function sessionWithRequirements(request: APIRequestContext): Promise<string> {
  const created = await request.post("/api/sessions");
  const { session_id: id } = await created.json();
  await expect(await request.put(`/api/sessions/${id}/vacancy`, { data: { text: VACANCY } })).toBeOK();
  await expect(await request.post(`/api/sessions/${id}/requirements/extract`)).toBeOK();
  return id;
}

const orderStored = (page: Page) =>
  page.waitForResponse((response) => response.url().endsWith("/requirements/order") && response.ok());

test("cards dragged by mouse and by keyboard stay in their new columns", async ({ page, request }) => {
  await page.goto(`/s/${await sessionWithRequirements(request)}/requirements`);
  const cards = (column: string) => page.getByRole("region", { name: column }).getByRole("article");
  const card = (column: string, name: string) =>
    page.getByRole("region", { name: column }).getByRole("article", { name, exact: true });

  const byMouse = orderStored(page);
  await card("Must have", "Docker").dragTo(card("Critical", "Python"), { steps: 10 });
  await byMouse;

  const byKeyboard = orderStored(page);
  await card("Must have", "Git").getByText("Git", { exact: true }).focus();
  await page.keyboard.press("Space");
  // Each key only after the announcement: before it, the drag is not ready for the next one.
  await expect(page.getByText("Picked up “Git” in Must have.")).toBeAttached();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("“Git” is over Nice to have.")).toBeAttached();
  await page.keyboard.press("Space");
  await byKeyboard;

  await page.reload();
  await expect(cards("Critical")).toHaveCount(2);
  await expect(card("Critical", "Docker")).toBeVisible();
  await expect(cards("Must have")).toHaveCount(0);
  await expect(cards("Nice to have")).toHaveCount(2);
  await expect(card("Nice to have", "Git")).toBeVisible();
});
