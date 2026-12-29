import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { writeVacancyDraft } from "@/session/vacancy-draft-storage";
import { buildConfig, buildSession, buildVacancyDraft, buildVacancyText } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { type ExtractionBackend, serveExtraction } from "@/test/session-backend";

const HINT_BLANK = "Paste the text or upload a file to continue.";

async function openVacancy(backend: ExtractionBackend = {}) {
  const served = serveExtraction(backend);
  const app = renderApp("/s/session-1/vacancy");
  await screen.findByRole("textbox", { name: "Vacancy text" });
  return { ...app, ...served };
}

const textArea = () => screen.getByRole("textbox", { name: "Vacancy text" });
const nameInput = () => screen.getByRole("textbox", { name: "Vacancy name" });
const extractButton = () => screen.getByRole("button", { name: /extract requirements/i });
const type = (text: string) => fireEvent.change(textArea(), { target: { value: text } });
const cutLink = () => screen.queryByRole("button", { name: "Cut the end" });
const edited = () => screen.queryByText("Edited");
const stored = buildSession({ has_vacancy: true });
const extracted = buildSession({ has_vacancy: true, requirement_count: 1 });

describe("VacancyPage", () => {
  it("starts with an empty editor and the limits of the config", async () => {
    const config = buildConfig({ file_extensions: [".md", ".txt"], max_file_bytes: 3 * 1_048_576 });
    await openVacancy({ config });

    expect(screen.getByRole("heading", { level: 1, name: "Start with the vacancy" })).toBeInTheDocument();
    expect(
      screen.getByText(
        "Paste the text or drop a file here. The model will turn it into a list of requirements you can edit.",
      ),
    ).toBeInTheDocument();
    expect(nameInput()).toHaveAttribute("placeholder", "Vacancy name (optional)");
    expect(nameInput()).toHaveAttribute("maxlength", String(config.max_vacancy_name_chars));
    expect(textArea()).toHaveValue("");
    expect(screen.getByRole("button", { name: "Upload a file" })).toBeInTheDocument();
    expect(screen.getByText("MD, TXT, up to 3 MB")).toBeInTheDocument();
    expect(screen.getByText("0 / 8,000")).toBeInTheDocument();
    expect(extractButton()).toHaveAccessibleName("Extract requirements");
  });

  it.each([
    ["nothing", "", HINT_BLANK],
    ["only whitespace", "  \n\t ", HINT_BLANK],
    ["one character less than the minimum", `${"a ".repeat(39)}\n`, "The text is too short. Add at least 1 character."],
    ["much less than the minimum", "abc", "The text is too short. Add at least 37 characters."],
    ["one emoji less than the minimum", "👍".repeat(39), "The text is too short. Add at least 1 character."],
  ])("asks for more with %s", async (_case, text, hint) => {
    await openVacancy();

    type(text);

    expect(extractButton()).toBeDisabled();
    expect(extractButton()).toHaveAccessibleDescription(hint);
    expect(cutLink()).not.toBeInTheDocument();
  });

  it.each([
    ["the minimum", "a ".repeat(40)],
    ["the maximum", "a".repeat(8_000)],
    ["the maximum in emoji", "👍".repeat(8_000)],
  ])("allows the extraction of exactly %s", async (_case, text) => {
    await openVacancy();

    type(text);

    expect(extractButton()).toBeEnabled();
    expect(extractButton()).toHaveAccessibleDescription("");
  });

  it.each([
    [1, "The text is 1 character over the limit. Shorten it to continue.", "8,001 / 8,000"],
    [1_200, "The text is 1,200 characters over the limit. Shorten it to continue.", "9,200 / 8,000"],
  ])("cuts the end of a text %i over the limit", async (excess, hint, counter) => {
    const { user } = await openVacancy();

    type(`${"👍".repeat(8_000)}${"b".repeat(excess)}`);

    expect(extractButton()).toBeDisabled();
    expect(extractButton()).toHaveAccessibleDescription(expect.stringContaining(hint));
    expect(screen.getByText(counter)).toHaveClass("text-bad");

    await user.click(screen.getByRole("button", { name: "Cut the end" }));

    expect(textArea()).toHaveValue("👍".repeat(8_000));
    expect(screen.getByText("8,000 / 8,000")).not.toHaveClass("text-bad");
    expect(extractButton()).toBeEnabled();
    expect(cutLink()).not.toBeInTheDocument();
  });

  it("shows the stored vacancy", async () => {
    const vacancy = buildVacancyText();
    await openVacancy({ session: stored, vacancy });

    await waitFor(() => expect(textArea()).toHaveValue(vacancy.text));
    expect(nameInput()).toHaveValue(vacancy.name);
    expect(edited()).not.toBeInTheDocument();
  });

  it("prefers the draft to the stored vacancy", async () => {
    const draft = buildVacancyDraft();
    writeVacancyDraft("session-1", draft);
    const { queryClient } = await openVacancy({ session: stored });
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    expect(textArea()).toHaveValue(draft.text);
    expect(nameInput()).toHaveValue(draft.name);
  });

  it("keeps an emptied field empty when the stored vacancy arrives again", async () => {
    const vacancy = buildVacancyText();
    const { queryClient, state } = await openVacancy({ session: stored, vacancy });
    await waitFor(() => expect(textArea()).toHaveValue(vacancy.text));

    type("");
    state.vacancy = buildVacancyText({ text: "Changed on the server" });
    await queryClient.invalidateQueries();

    expect(textArea()).toHaveValue("");
  });

  it("offers to load the stored vacancy again when it cannot be read", async () => {
    const vacancy = buildVacancyText();
    serveExtraction({ session: stored, vacancy });
    server.use(http.get("/api/sessions/session-1/vacancy", () => HttpResponse.error(), { once: true }));
    const { user } = renderApp("/s/session-1/vacancy");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cannot reach the server. Check that the backend is running.",
    );
    expect(screen.queryByRole("textbox", { name: "Vacancy text" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => expect(textArea()).toHaveValue(vacancy.text));
  });

  it("marks a change of an extracted vacancy as edited", async () => {
    const vacancy = buildVacancyText();
    await openVacancy({ session: extracted, vacancy });
    await waitFor(() => expect(textArea()).toHaveValue(vacancy.text));
    expect(edited()).not.toBeInTheDocument();

    type(`${vacancy.text} More.`);
    expect(edited()).toBeInTheDocument();

    type(vacancy.text);
    expect(edited()).not.toBeInTheDocument();
  });

  it("does not mark a change of a vacancy without requirements", async () => {
    const vacancy = buildVacancyText();
    await openVacancy({ session: stored, vacancy });
    await waitFor(() => expect(textArea()).toHaveValue(vacancy.text));

    type("Another text");

    expect(edited()).not.toBeInTheDocument();
  });

  it("keeps the draft when the step changes", async () => {
    const { user } = await openVacancy({ session: extracted });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    type("A text that is not saved yet");

    await user.click(screen.getByRole("link", { name: "Requirements" }));
    await user.click(screen.getByRole("link", { name: "Vacancy" }));

    expect(textArea()).toHaveValue("A text that is not saved yet");
  });

  it("restores the draft after a reload, with its file and 'Edited'", async () => {
    const draft = buildVacancyDraft({ file: { name: "vacancy.txt", text: "Text of the file" } });
    const first = await openVacancy();
    writeVacancyDraft("session-1", draft);
    first.unmount();

    await openVacancy();

    expect(textArea()).toHaveValue(draft.text);
    expect(nameInput()).toHaveValue(draft.name);
    expect(screen.getByText("Loaded from vacancy.txt")).toBeInTheDocument();
    expect(edited()).toBeInTheDocument();
  });

  it("stores an edit of the name and of the text", async () => {
    await openVacancy();

    fireEvent.change(nameInput(), { target: { value: "Tester" } });
    type("Some text");

    await waitFor(() =>
      expect(JSON.parse(sessionStorage.getItem("resume-screening.vacancy-draft.session-1") ?? "null")).toEqual({
        name: "Tester",
        text: "Some text",
        file: null,
      }),
    );
  });

  it("works without a usable storage", async () => {
    for (const method of ["getItem", "setItem", "removeItem"] as const) {
      const real = Storage.prototype[method];
      vi.spyOn(Storage.prototype, method).mockImplementation(function (this: Storage, key: string, value?: string) {
        if (this === sessionStorage) throw new DOMException("Full", "QuotaExceededError");
        return (real as (key: string, value?: string) => string | null).call(this, key, value) as never;
      });
    }
    await openVacancy();

    type("Some text");
    window.dispatchEvent(new Event("pagehide"));

    expect(textArea()).toHaveValue("Some text");
  });

  it("removes the stored draft once the session has expired", async () => {
    writeVacancyDraft("session-1", buildVacancyDraft());
    await openVacancy();
    server.use(
      http.get("/api/sessions/session-1/resumes", () =>
        HttpResponse.json({ detail: { code: "session_not_found", message: "Session not found." } }, { status: 404 }),
      ),
    );

    const { client } = await import("@/api/client");
    await client.GET("/api/sessions/{session_id}/resumes", { params: { path: { session_id: "session-1" } } });

    await screen.findByRole("alertdialog", { name: "The session no longer exists" });
    expect(sessionStorage.getItem("resume-screening.vacancy-draft.session-1")).toBeNull();
  });
});

describe("saving the name", () => {
  it("saves a changed name of a stored vacancy on blur and shows the answer's name", async () => {
    const { user, calls, queryClient } = await openVacancy({ session: stored });
    await waitFor(() => expect(nameInput()).not.toHaveValue(""));

    await user.clear(nameInput());
    await user.type(nameInput(), "Tester ");
    await user.tab();

    await waitFor(() => expect(nameInput()).toHaveValue("Tester"));
    expect(calls).toEqual([["PATCH vacancy", { name: "Tester " }]]);
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    await user.click(nameInput());
    await user.tab();
    expect(calls).toHaveLength(1);
  });

  it.each([
    ["an unchanged name", stored],
    ["a vacancy that is not stored", buildSession()],
  ])("saves nothing for %s", async (_case, session) => {
    const { user, calls, queryClient } = await openVacancy({ session });
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    await user.click(nameInput());
    if (!session.has_vacancy) await user.type(nameInput(), "Tester");
    await user.tab();

    expect(calls).toEqual([]);
  });

  /** Saves the name "Tester", with an answer that waits. */
  async function holdSave() {
    const app = await openVacancy({ session: stored });
    await waitFor(() => expect(nameInput()).not.toHaveValue(""));
    const held = holdAnswer(() => HttpResponse.json({ name: "Tester" }));
    server.use(http.patch("/api/sessions/session-1/vacancy", held.answer));
    fireEvent.change(nameInput(), { target: { value: "Tester " } });
    fireEvent.blur(nameInput());
    return { ...app, release: held.release };
  }

  it("keeps a name that was changed again while it was saved", async () => {
    const { release, queryClient } = await holdSave();
    fireEvent.change(nameInput(), { target: { value: "Developer" } });

    release();
    await waitFor(() =>
      expect(queryClient.getQueryData(["session", "session-1", "vacancy"])).toMatchObject({ name: "Tester" }),
    );

    expect(nameInput()).toHaveValue("Developer");
  });

  it("brings back neither the draft nor the old text when the answer comes after the extraction", async () => {
    const { user, release, currentPath, queryClient } = await holdSave();
    type("A new text of the vacancy that is long enough to be extracted.");
    await user.click(extractButton());
    await waitFor(() => expect(currentPath()).toBe("/s/session-1/requirements"));

    release();

    const text = "A new text of the vacancy that is long enough to be extracted.";
    await waitFor(() =>
      expect(queryClient.getQueryData(["session", "session-1", "vacancy"])).toEqual({ name: "Tester", text }),
    );
    await user.click(screen.getByRole("link", { name: "Vacancy" }));

    expect(textArea()).toHaveValue("A new text of the vacancy that is long enough to be extracted.");
    expect(sessionStorage.getItem("resume-screening.vacancy-draft.session-1")).toBeNull();
  });

  it("says why the name could not be saved and keeps it", async () => {
    const { user } = await openVacancy({ session: stored });
    await waitFor(() => expect(nameInput()).not.toHaveValue(""));
    server.use(http.patch("/api/sessions/session-1/vacancy", () => HttpResponse.error()));

    await user.clear(nameInput());
    await user.type(nameInput(), "Tester");
    await user.tab();

    expect(await screen.findByText("Cannot reach the server. Check that the backend is running.")).toBeInTheDocument();
    expect(nameInput()).toHaveValue("Tester");
  });
});
