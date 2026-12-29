import { expect, it } from "vitest";
import { buildSession } from "@/test/factories";
import { isReachable, STEPS } from "./steps";

it.each([
  [0, 0, false, ["vacancy"]],
  [0, 2, false, ["vacancy"]],
  [3, 0, false, ["vacancy", "requirements", "resumes"]],
  [3, 2, false, ["vacancy", "requirements", "resumes", "results"]],
  [3, 2, true, ["vacancy"]],
])("with %i requirements, %i resumes and extracting=%s reaches %j", (requirements, resumes, extracting, steps) => {
  const session = buildSession({ requirement_count: requirements, resume_count: resumes, extracting });

  expect(STEPS.filter((step) => isReachable(step.path, session)).map((step) => step.path)).toEqual(steps);
});

it("does not reach a step that does not exist", () => {
  expect(isReachable("settings", buildSession({ requirement_count: 1, resume_count: 1 }))).toBe(false);
});
