import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { writeVacancyDraft } from "@/session/vacancy-draft-storage";
import { advance, useFakeClock } from "@/test/clock";
import { focusInDialog } from "@/test/dialogs";
import {
  buildEvaluationStatus,
  buildRequirement,
  buildRequirements,
  buildResults,
  buildSession,
  buildSessionCreated,
  buildVacancyDraft,
  buildVacancyText,
} from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { type ExtractionBackend, serveExtraction, serveSession, sessionGone } from "@/test/session-backend";

const KEY = "resume-screening.vacancy-draft.session-1";
const REPLACE_BODY = "The current requirements, including your edits and all scores, will be lost. Resumes stay.";
const draft = buildVacancyDraft();
const two = buildRequirements({ items: [buildRequirement({ id: 1 }), buildRequirement({ id: 2 })] });
const withRequirements = buildSession({ has_vacancy: true, requirement_count: 1 });
const extracting = buildSession({ has_vacancy: true, extracting: true });
const failedAgain = buildSession({ has_vacancy: true, requirement_count: 1, extraction_failed: true });
const failure = () =>
  HttpResponse.json({ detail: { code: "llm_failed", message: "The model failed." } }, { status: 502 });

async function openVacancy(backend: ExtractionBackend = {}) {
  const served = serveExtraction(backend);
  const app = renderApp("/s/session-1/vacancy");
  await screen.findByRole("textbox", { name: "Vacancy text" });
  return { ...app, ...served };
}

const textArea = () => screen.getByRole("textbox", { name: "Vacancy text" });
const type = (text: string) => fireEvent.change(textArea(), { target: { value: text } });
const button = (name: string) => screen.getByRole("button", { name });
const running = () => screen.findByRole("button", { name: "Extracting requirements" });
const requests = (text: string, name: string) => [
  ["PUT vacancy", { name, text, replace: true }],
  ["POST requirements/extract", { replace: true }],
];

describe("extraction", () => {
  it("saves and extracts a first vacancy without a question, then opens the requirements", async () => {
    const { user, calls, currentPath } = await openVacancy({ requirements: two });
    type(draft.text);

    await user.click(button("Extract requirements"));

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(calls).toEqual(requests(draft.text, ""));
    expect(await screen.findByText("2 requirements extracted")).toBeInTheDocument();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("drops the draft, so the stored vacancy is shown afterwards", async () => {
    writeVacancyDraft("session-1", buildVacancyDraft({ file: { name: "vacancy.txt", text: "Old" } }));
    const { user, currentPath, state } = await openVacancy();

    await user.click(button("Extract requirements"));
    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(await screen.findByText("1 requirement extracted")).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Vacancy" }));

    expect(textArea()).toHaveValue(state.vacancy.text);
    expect(screen.queryByText("Loaded from vacancy.txt")).not.toBeInTheDocument();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("is read-only while it runs, also after a change of step", async () => {
    const held = holdAnswer(() => HttpResponse.json(buildRequirements()));
    const { user, currentPath } = await openVacancy({ extract: held.answer });
    type(draft.text);

    await user.click(button("Extract requirements"));

    expect(await running()).toBeDisabled();
    expect(textArea()).toHaveAttribute("readonly");
    expect(screen.getByRole("textbox", { name: "Vacancy name" })).toHaveAttribute("readonly");
    expect(button("Upload a file")).toBeDisabled();
    expect(await running()).toHaveAccessibleDescription("");
    held.release();
    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
  });

  it("keeps running when the step changes meanwhile", async () => {
    // Before the server is asked again: afterwards the other steps are closed.
    useFakeClock();
    const held = holdAnswer(failure);
    const { user } = await openVacancy({ session: withRequirements, extract: held.answer });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    type(draft.text);
    await user.click(button("Re-extract requirements"));
    await user.click(await screen.findByRole("button", { name: "Re-extract" }));
    await running();

    await user.click(screen.getByRole("link", { name: "Requirements" }));
    await user.click(screen.getByRole("link", { name: "Vacancy" }));

    expect(await running()).toBeDisabled();
    held.release();
    expect(await screen.findByRole("alert")).toHaveTextContent("The model failed.");
  });

  it("asks before the requirements are replaced", async () => {
    const { user, calls } = await openVacancy({ session: withRequirements });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    type(draft.text);

    await user.click(button("Re-extract requirements"));

    expect(await screen.findByRole("alertdialog", { name: "Replace all requirements?" })).toHaveAccessibleDescription(
      REPLACE_BODY,
    );
    expect(screen.queryByRole("button", { name: "Download CSV" })).not.toBeInTheDocument();
    await user.click(button("Cancel"));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(calls).toEqual([]);
  });

  it("replaces the requirements on Enter", async () => {
    const { user, calls, currentPath } = await openVacancy({ session: withRequirements });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    type(draft.text);

    await user.click(button("Re-extract requirements"));
    await focusInDialog("Replace all requirements?");
    await user.keyboard("{Enter}");

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(calls).toEqual(requests(draft.text, "Backend developer"));
  });

  it("says that the evaluation will stop and offers the results, then replaces", async () => {
    const { user, calls, currentPath, queryClient } = await openVacancy({
      session: withRequirements,
      evaluation: buildEvaluationStatus({ running: true }),
      results: buildResults(),
    });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    type(draft.text);

    await user.click(button("Re-extract requirements"));

    const dialog = await screen.findByRole("alertdialog", { name: "Replace all requirements?" });
    expect(dialog).toHaveAccessibleDescription(`${REPLACE_BODY} The running evaluation will stop.`);
    expect(button("Download CSV")).toBeInTheDocument();
    await user.click(button("Re-extract"));
    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(calls).toEqual(requests(draft.text, "Backend developer"));
  });

  it("shows why it failed, keeps the text and repeats without a question", async () => {
    let attempts = 0;
    const { user, calls, currentPath, state } = await openVacancy({
      session: withRequirements,
      extract: () => {
        attempts += 1;
        if (attempts === 1) return failure();
        state.session = withRequirements;
        return HttpResponse.json(buildRequirements());
      },
    });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    type(draft.text);
    await user.click(button("Re-extract requirements"));
    await user.click(await screen.findByRole("button", { name: "Re-extract" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The model failed. Your text is kept.");
    expect(currentPath()).toBe("/s/session-1/vacancy");
    expect(textArea()).toHaveValue(draft.text);
    // The changed vacancy has removed the old requirements.
    expect(button("Extract requirements")).toBeEnabled();
    await waitFor(() => expect(JSON.parse(sessionStorage.getItem(KEY) ?? "null")?.text).toBe(draft.text));

    await user.click(button("Try again"));

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(calls).toHaveLength(4);
  });

  it("offers no repeat of a text that cannot be extracted", async () => {
    const { user } = await openVacancy({ extract: failure });
    type(draft.text);
    await user.click(button("Extract requirements"));
    await screen.findByRole("alert");

    type("short");

    expect(button("Try again")).toBeDisabled();
  });

  it("opens no error when the session expired meanwhile", async () => {
    const { user } = await openVacancy({ extract: sessionGone });
    type(draft.text);

    await user.click(button("Extract requirements"));

    await screen.findByRole("alertdialog", { name: "The session no longer exists" });
    expect(screen.queryByText("Session not found.", { exact: false })).not.toBeInTheDocument();
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("stays silent when the session is started over meanwhile", async () => {
    const held = holdAnswer(sessionGone);
    const { user, currentPath } = await openVacancy({ extract: held.answer });
    type(draft.text);
    await user.click(button("Extract requirements"));
    await running();
    serveSession({ session: buildSession({ session_id: "session-2" }) });
    server.use(
      http.delete("/api/sessions/session-1", () => {
        held.release();
        return new HttpResponse(null, { status: 204 });
      }),
      http.post("/api/sessions", () =>
        HttpResponse.json(buildSessionCreated({ session_id: "session-2" }), { status: 201 }),
      ),
    );

    await user.click(button("New screening"));
    await user.click(button("Delete and start new"));

    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));
    expect(await screen.findByRole("textbox", { name: "Vacancy text" })).toHaveValue("");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.queryByText("Session not found.", { exact: false })).not.toBeInTheDocument();
    window.dispatchEvent(new Event("pagehide"));
    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it("does not take its own extraction for one of before a reload", async () => {
    useFakeClock();
    const held = holdAnswer(() => HttpResponse.json(buildRequirements()));
    const { user, currentPath, state, queryClient } = await openVacancy({ extract: held.answer });
    type(draft.text);
    await user.click(button("Extract requirements"));
    await running();

    state.session = extracting;
    await queryClient.refetchQueries({ queryKey: ["session", "session-1"], exact: true });
    state.session = withRequirements;
    await advance(1_000);

    expect(currentPath()).toBe("/s/session-1/vacancy");
    held.release();
    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(await screen.findAllByText("1 requirement extracted")).toHaveLength(1);
  });
});

describe("its own extraction", () => {
  const session = buildSession({ has_vacancy: true, requirement_count: 1, resume_count: 2 });
  const RUNNING = " The running work will stop.";

  beforeEach(useFakeClock);

  /** Re-extracts the unchanged vacancy; the server reports it as running until `finish`. */
  async function reExtract(answer: () => Response) {
    const held = holdAnswer(answer);
    const app = await openVacancy({
      session,
      vacancy: buildVacancyText({ text: draft.text }),
      extract: async () => {
        const response = await held.answer();
        app.state.session = session;
        return response;
      },
    });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    await app.user.click(button("Re-extract requirements"));
    await app.user.click(await screen.findByRole("button", { name: "Re-extract" }));
    await waitFor(() => expect(app.calls).toHaveLength(2));
    app.state.session = { ...session, extracting: true };
    return { ...app, finish: held.release };
  }

  /** The reads of the session from now on. */
  function sessionReads() {
    const reads = { count: 0 };
    server.events.on("request:start", ({ request }) => {
      if (request.method === "GET" && new URL(request.url).pathname === "/api/sessions/session-1") reads.count += 1;
    });
    return reads;
  }

  const closed = () =>
    waitFor(() => {
      for (const name of ["Requirements", "Resumes", "Results"]) expect(button(name)).toBeDisabled();
    });

  async function expectNoMoreReads(queryClient: Awaited<ReturnType<typeof openVacancy>>["queryClient"]) {
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    const reads = sessionReads();
    await advance(1_000);
    await advance(1_000);
    expect(reads.count).toBe(0);
  }

  afterEach(() => server.events.removeAllListeners());

  it("closes the other steps and names the running work", async () => {
    const { user } = await reExtract(() => HttpResponse.json(buildRequirements()));

    await advance(1_000);

    await closed();
    await user.click(button("New screening"));
    expect(await screen.findByRole("alertdialog", { name: "Start a new screening?" })).toHaveAccessibleDescription(
      expect.stringContaining(RUNNING),
    );
  });

  it("ends on the requirements with one toast and stops asking for the session", async () => {
    const { finish, currentPath, queryClient } = await reExtract(() => HttpResponse.json(buildRequirements()));
    await advance(1_000);
    await closed();

    finish();

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(await screen.findAllByText("1 requirement extracted")).toHaveLength(1);
    await expectNoMoreReads(queryClient);
    expect(currentPath()).toBe("/s/session-1/requirements");
    expect(screen.getAllByText("1 requirement extracted")).toHaveLength(1);
  });

  it("shows the failure and stops asking for the session", async () => {
    const { finish, currentPath, queryClient } = await reExtract(failure);
    await advance(1_000);
    await closed();

    finish();

    expect(await screen.findByRole("alert")).toHaveTextContent("The model failed.");
    expect(screen.getByRole("link", { name: "Requirements" })).toBeInTheDocument();
    await expectNoMoreReads(queryClient);
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it("ignores a read of the session that answers after the end", async () => {
    const { finish, currentPath, queryClient } = await reExtract(() => HttpResponse.json(buildRequirements()));
    const late = holdAnswer(() => HttpResponse.json({ ...session, extracting: true }));
    let asked = false;
    server.use(
      http.get(
        "/api/sessions/session-1",
        () => {
          asked = true;
          return late.answer();
        },
        { once: true },
      ),
    );
    await advance(1_000);
    await waitFor(() => expect(asked).toBe(true));

    finish();
    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    late.release();
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(queryClient.getQueryData(["session", "session-1"])).toEqual(session);
    expect(currentPath()).toBe("/s/session-1/requirements");
  });
});

describe("a reload during an extraction", () => {
  beforeEach(useFakeClock);

  async function reload() {
    writeVacancyDraft("session-1", draft);
    const app = await openVacancy({ session: extracting });
    expect(await running()).toBeDisabled();
    expect(textArea()).toHaveAttribute("readonly");
    return app;
  }

  it("shows the running state and then opens the requirements", async () => {
    const { state, currentPath } = await reload();
    await advance(1_000);
    expect(currentPath()).toBe("/s/session-1/vacancy");

    state.session = withRequirements;
    await advance(1_000);

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(sessionStorage.getItem(KEY)).toBeNull();
    expect(screen.queryByText("requirement extracted", { exact: false })).not.toBeInTheDocument();
  });

  it("shows the failure of a new extraction next to the old requirements", async () => {
    const { state, currentPath } = await reload();

    state.session = failedAgain;
    await advance(1_000);

    expect(await screen.findByRole("alert")).toHaveTextContent("The requirements could not be extracted.");
    expect(currentPath()).toBe("/s/session-1/vacancy");
    expect(textArea()).toHaveValue(draft.text);
    expect(sessionStorage.getItem(KEY)).not.toBeNull();
  });

  it("shows a failure from before the page was opened, but not while it tries again", async () => {
    const held = holdAnswer(failure);
    const vacancy = buildVacancyText({ text: draft.text });
    const { user } = await openVacancy({ session: failedAgain, vacancy, extract: held.answer });
    expect(await screen.findByRole("alert")).toHaveTextContent("The requirements could not be extracted.");
    await waitFor(() => expect(button("Try again")).toBeEnabled());

    await user.click(button("Try again"));

    await running();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    held.release();
    expect(await screen.findByRole("alert")).toHaveTextContent("The model failed.");
  });

  it("shows the failure when there are no requirements, and can try again", async () => {
    const { user, state, currentPath, calls } = await reload();

    state.session = buildSession({ has_vacancy: true });
    await advance(1_000);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The requirements could not be extracted. Your text is kept.",
    );
    expect(textArea()).toHaveValue(draft.text);

    await user.click(button("Try again"));

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));
    expect(calls).toEqual(requests(draft.text, draft.name));
  });
});
