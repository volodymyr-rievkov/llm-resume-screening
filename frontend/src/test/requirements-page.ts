import { screen, waitFor, within } from "@testing-library/react";
import { expect } from "vitest";
import type { Category, Requirement } from "@/api/types";
import { buildCategoryConfig, buildConfig, buildRequirement, buildRequirements } from "./factories";
import { renderApp } from "./render";
import { type RequirementsBackend, serveRequirements } from "./session-backend";

/** Limits of two, two and one, so that a column is full quickly. */
export const boardConfig = () =>
  buildConfig({
    session_ttl_seconds: 86_400,
    max_requirement_chars: 90,
    categories: {
      critical: buildCategoryConfig({ limit: 2, weight: 0.6 }),
      must_have: buildCategoryConfig({ limit: 2, weight: 0.3 }),
      nice_to_have: buildCategoryConfig({ limit: 1, weight: 0.1 }),
    },
  });

export const requirement = (id: number, category: Category, text: string, overrides: Partial<Requirement> = {}) =>
  buildRequirement({ id, category, text, ...overrides });

/** Two cards in Critical, which is full, one above and one below the line of Nice to have. */
export const python = requirement(1, "critical", "Python");
export const sql = requirement(2, "critical", "SQL", { rated: true });
export const docker = requirement(3, "nice_to_have", "Docker");
export const cloud = requirement(4, "nice_to_have", "Cloud", { included: false });
export const fourCards = () => buildRequirements({ items: [python, sql, docker, cloud] });

export async function openRequirements(backend: RequirementsBackend = {}) {
  const served = serveRequirements({ config: boardConfig(), requirements: fourCards(), ...backend });
  const app = renderApp(`/s/${served.session.session_id}/requirements`);
  await screen.findByRole("heading", { level: 2, name: "Critical" });
  await waitFor(() => expect(app.queryClient.isFetching()).toBe(0));
  return { ...app, ...served };
}

export const column = (name: string) => screen.getByRole("region", { name });
export const card = (text: string) => screen.getByRole("article", { name: text });
export const cardButton = (text: string, name: string) => within(card(text)).getByRole("button", { name });
/** `hidden`: also while a dialog hides the page from assistive tech. */
export const cardTexts = (name: string, { hidden = false } = {}) =>
  within(screen.getByRole("region", { name, hidden }))
    .queryAllByRole("article", { hidden })
    .map((item) => document.getElementById(item.getAttribute("aria-labelledby") as string)?.textContent);
