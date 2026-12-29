import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { advance, useFakeClock } from "@/test/clock";
import { buildEvaluationStatus, buildResume } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { cardButton, openRequirements, sql } from "@/test/requirements-page";
import { openResumes, row } from "@/test/resumes-page";
import { server } from "@/test/server";

const running = buildEvaluationStatus({ running: true, pending: 2, processing: 1 });
const anyToast = () => document.querySelector("[data-sonner-toast]");

/** The resumes step with a running evaluation, on a fake clock. */
async function openRunning() {
  const app = await openResumes({ resumes: [buildResume()], evaluation: running });
  const tick = async () => {
    await advance(1_000);
    await waitFor(() => expect(app.queryClient.isFetching()).toBe(0));
  };
  return { ...app, tick, before: { ...app.state.reads } };
}

describe("useEvaluationWatcher", () => {
  beforeEach(() => useFakeClock());

  it("polls only while the evaluation runs", async () => {
    const { state, tick, before } = await openRunning();

    await tick();
    expect(state.reads.evaluation).toBe(before.evaluation + 1);
    state.evaluation = buildEvaluationStatus({ done: 3 });
    await tick();
    await tick();
    await tick();

    expect(state.reads.evaluation).toBe(before.evaluation + 2);
  });

  it.each([
    ["a resume is done", buildEvaluationStatus({ running: true, done: 1, pending: 2 })],
    ["a resume fails", buildEvaluationStatus({ running: true, failed: 1, pending: 2 })],
    ["the evaluation is stopped", buildEvaluationStatus({ pending: 3 })],
  ])("loads the resumes and results again when %s", async (_case, next) => {
    const { state, tick, before } = await openRunning();
    state.evaluation = next;
    state.resumes = [buildResume({ status: "done" })];

    await tick();

    expect(state.reads.resumes).toBe(before.resumes + 1);
    expect(state.reads.results).toBe(before.results + 1);
    expect(within(row("jane-doe.pdf")).getByText("Evaluated")).toBeInTheDocument();
  });

  it("loads nothing while nothing is finished", async () => {
    const { state, tick, before } = await openRunning();
    state.evaluation = buildEvaluationStatus({ running: true, pending: 1, processing: 2 });

    await tick();

    expect(state.reads.resumes).toBe(before.resumes);
    expect(state.reads.results).toBe(before.results);
  });

  it.each([
    ["All resumes evaluated", buildEvaluationStatus({ done: 3 })],
    ["Finished, 1 resume failed", buildEvaluationStatus({ done: 2, failed: 1 })],
    ["Finished, 2 resumes failed", buildEvaluationStatus({ done: 1, failed: 2 })],
  ])("says %s at the end, on any step", async (message, next) => {
    const { user, state, tick } = await openRunning();
    await user.click(screen.getByRole("link", { name: /Vacancy/ }));
    state.evaluation = next;

    await tick();

    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it.each([
    ["some are waiting", buildEvaluationStatus({ done: 1, pending: 2 })],
    ["one failed and others are waiting", buildEvaluationStatus({ failed: 1, pending: 2 })],
  ])("says nothing when the evaluation was stopped and %s", async (_case, next) => {
    const { state, tick } = await openRunning();
    state.evaluation = next;

    await tick();

    expect(anyToast()).toBeNull();
  });

  it("says nothing about an evaluation it has not seen running", async () => {
    await openResumes({ resumes: [buildResume()], evaluation: buildEvaluationStatus({ done: 3 }) });

    expect(anyToast()).toBeNull();
  });

  it("loads the ratings again when a running evaluation ends", async () => {
    const { state } = await openRequirements({ evaluation: running });
    const before = state.reads;
    state.evaluation = buildEvaluationStatus({ done: 1 });

    await advance(1_000);

    await waitFor(() => expect(state.reads).toBe(before + 1));
  });

  it("leaves the requirements to a change that is on its way", async () => {
    const { user, state, calls, queryClient } = await openRequirements({ evaluation: running });
    const held = holdAnswer(() => HttpResponse.json(state.requirements));
    server.use(http.delete("/api/sessions/session-1/requirements/:id", held.answer));
    await user.click(cardButton(sql.text, "Delete"));
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete" }));
    await user.click(await screen.findByRole("button", { name: "Stop and edit" }));
    await waitFor(() => expect(queryClient.isMutating()).toBe(1));
    const before = state.reads;
    state.evaluation = buildEvaluationStatus({ done: 1 });

    await advance(1_000);
    await screen.findByText("All resumes evaluated");

    expect(state.reads).toBe(before);
    expect(calls).toEqual([]);
    held.release();
    await waitFor(() => expect(queryClient.isMutating()).toBe(0));
  });
});
