import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { client } from "@/api/client";
import { advance, useFakeClock } from "@/test/clock";
import { focusInDialog } from "@/test/dialogs";
import {
  buildEvaluationStatus,
  buildResults,
  buildSession,
  buildSessionCreated,
  buildVacancyDraft,
} from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { type SessionBackend, serveSession, sessionGone } from "@/test/session-backend";
import { readStoredSession } from "./stored-session";
import { readVacancyDraft, writeVacancyDraft } from "./vacancy-draft-storage";

const BODY = "The vacancy, requirements, resumes and scores will be deleted. This cannot be undone.";
const RUNNING = " The running work will stop.";

const dialog = () => screen.findByRole("alertdialog", { name: "Start a new screening?" });
const startOver = () => screen.getByRole("button", { name: "New screening" });
const confirmButton = () => screen.getByRole("button", { name: "Delete and start new" });

async function openSession(backend: SessionBackend = {}) {
  serveSession(backend);
  const app = renderApp("/s/session-1/vacancy");
  await screen.findByRole("heading", { level: 1 });
  return app;
}

/** Answers the deletion and the creation of a session, and records their order. */
function serveReplacement(
  deletion: () => Response | Promise<Response> = () => new HttpResponse(null, { status: 204 }),
) {
  const calls: string[] = [];
  serveSession({ session: buildSession({ session_id: "session-2" }) });
  server.use(
    http.delete("/api/sessions/session-1", () => {
      calls.push("delete");
      return deletion();
    }),
    http.post("/api/sessions", () => {
      calls.push("create");
      return HttpResponse.json(buildSessionCreated({ session_id: "session-2" }), { status: 201 });
    }),
  );
  return calls;
}

const heldDeletion = () => holdAnswer(() => new HttpResponse(null, { status: 204 }));

const lateAnswer = () => {
  server.use(http.post("/api/sessions/session-1/requirements/extract", () => sessionGone()));
  return client.POST("/api/sessions/{session_id}/requirements/extract", {
    params: { path: { session_id: "session-1" } },
  });
};

describe("start over", () => {
  it("changes nothing when it is cancelled", async () => {
    const { user, currentPath } = await openSession();
    const calls = serveReplacement();

    await user.click(startOver());
    expect(await dialog()).toHaveAccessibleDescription(BODY);
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(calls).toEqual([]);
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it("deletes nothing on Enter", async () => {
    const { user, currentPath } = await openSession({ results: buildResults() });
    const calls = serveReplacement();
    await user.click(startOver());
    await dialog();
    await screen.findByRole("button", { name: "Download CSV" });
    await focusInDialog();

    await user.keyboard("{Enter}");

    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(calls).toEqual([]);
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it.each([
    ["is deleted", () => new HttpResponse(null, { status: 204 })],
    ["is already gone", () => sessionGone()],
  ])("opens a new session once the old one %s", async (_case, deletion) => {
    const { user, currentPath, queryClient } = await openSession();
    const calls = serveReplacement(deletion);

    await user.click(startOver());
    await user.click(confirmButton());

    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));
    await screen.findByRole("heading", { level: 1 });
    expect(calls).toEqual(["delete", "create"]);
    expect(readStoredSession()).toBe("session-2");
    expect(queryClient.getQueryCache().findAll({ queryKey: ["session", "session-1"] })).toEqual([]);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it.each([
    ["an extraction", { session: buildSession({ extracting: true }) }],
    ["an evaluation", { evaluation: buildEvaluationStatus({ running: true }) }],
  ])("says that %s will stop", async (_case, backend) => {
    const { user, queryClient } = await openSession(backend);
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    await user.click(startOver());

    expect(await dialog()).toHaveAccessibleDescription(BODY + RUNNING);
  });

  it.each([
    ["removes the vacancy draft of the old session", () => new HttpResponse(null, { status: 204 }), null],
    ["keeps the vacancy draft when the session cannot be deleted", () => HttpResponse.error(), buildVacancyDraft()],
  ])("%s", async (_case, deletion, left) => {
    writeVacancyDraft("session-1", buildVacancyDraft());
    const { user } = await openSession();
    const calls = serveReplacement(deletion);

    await user.click(startOver());
    await user.click(confirmButton());

    await waitFor(() => expect(calls.length).toBeGreaterThan(left ? 0 : 1));
    await screen.findByRole("textbox", { name: "Vacancy text" });
    window.dispatchEvent(new Event("pagehide"));
    expect(readVacancyDraft("session-1")).toEqual(left);
  });

  it("offers to download the results first", async () => {
    const { user } = await openSession({ results: buildResults() });

    await user.click(startOver());

    expect(await screen.findByRole("button", { name: "Download CSV" })).toBeInTheDocument();
  });

  it("ignores the old session from the confirmation on", async () => {
    useFakeClock();
    const { user, currentPath } = await openSession();
    const { answer, release } = heldDeletion();
    serveReplacement(answer);
    await user.click(startOver());
    await user.click(confirmButton());

    await lateAnswer();
    await advance(86_400_000);

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.queryByText("Session not found.")).not.toBeInTheDocument();

    release();
    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));
    await screen.findByRole("heading", { level: 1 });
    await lateAnswer();
    await advance(1_000);

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.queryByText("Session not found.")).not.toBeInTheDocument();
  });

  it("is not asked again while the session is being replaced", async () => {
    const { user, currentPath } = await openSession();
    const { answer, release } = heldDeletion();
    const calls = serveReplacement(answer);
    await user.click(startOver());
    await user.click(confirmButton());
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());

    await user.click(startOver());

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    release();
    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));
    expect(calls).toEqual(["delete", "create"]);
  });

  it("keeps the session and says why when it cannot be deleted", async () => {
    const { user, currentPath } = await openSession();
    const calls = serveReplacement(() => HttpResponse.error());

    await user.click(startOver());
    await user.click(confirmButton());

    expect(await screen.findByText("Cannot reach the server. Check that the backend is running.")).toBeInTheDocument();
    expect(calls).toEqual(["delete"]);
    expect(currentPath()).toBe("/s/session-1/vacancy");

    await lateAnswer();
    expect(await screen.findByRole("alertdialog", { name: "The session no longer exists" })).toBeInTheDocument();
  });

  it("leaves it to the start page when the new session cannot be created", async () => {
    const { user, currentPath } = await openSession();
    serveReplacement();
    server.use(http.post("/api/sessions", () => HttpResponse.error()));

    await user.click(startOver());
    await user.click(confirmButton());

    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(currentPath()).toBe("/");
    expect(readStoredSession()).toBeNull();
  });

  it("gives way to the expired dialog", async () => {
    const { user } = await openSession();
    await user.click(startOver());
    await dialog();

    await lateAnswer();

    expect(await screen.findByRole("alertdialog", { name: "The session no longer exists" })).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog", { name: "Start a new screening?" })).not.toBeInTheDocument();
  });
});
