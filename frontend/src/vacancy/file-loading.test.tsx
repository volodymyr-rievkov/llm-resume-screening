import { createEvent, fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { focusInDialog } from "@/test/dialogs";
import { buildConfig, buildFileText, buildRequirements, buildSession, buildSessionCreated } from "@/test/factories";
import { serveFileText } from "@/test/file-backend";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { serveExtraction, serveSession } from "@/test/session-backend";

const config = buildConfig({ max_file_bytes: 1_048_576, max_vacancy_name_chars: 20, session_ttl_seconds: 86_400 });
const answer = buildFileText({ text: "Senior developer with Python, FastAPI and PostgreSQL experience." });
const fileOf = (name: string, size = 10) => new File([new Uint8Array(size)], name);

async function openVacancy() {
  serveExtraction({ config });
  const calls = serveFileText(() => HttpResponse.json(answer));
  const app = renderApp("/s/session-1/vacancy");
  await screen.findByRole("textbox", { name: "Vacancy text" });
  return { ...app, calls };
}

const textArea = () => screen.getByRole("textbox", { name: "Vacancy text" });
const nameInput = () => screen.getByRole("textbox", { name: "Vacancy name" });
const type = (text: string) => fireEvent.change(textArea(), { target: { value: text } });
const picker = () => screen.getByLabelText<HTMLInputElement>("Vacancy file");
const drop = (...files: File[]) => fireEvent.drop(textArea(), { dataTransfer: { files, types: ["Files"] } });
const editor = () => screen.getByRole("group", { name: "Vacancy editor" });
const loadedFrom = (name: string) => screen.findByText(`Loaded from ${name}`);
const replaceDialog = () => screen.findByRole("alertdialog", { name: "Replace the current text?" });

describe("loading a vacancy file", () => {
  it("opens the file dialog from the button", async () => {
    const { user } = await openVacancy();
    let opened = 0;
    picker().addEventListener("click", () => {
      opened += 1;
    });

    await user.click(screen.getByRole("button", { name: "Upload a file" }));

    expect(opened).toBe(1);
    expect(picker()).toHaveAttribute("accept", config.file_extensions.join(","));
  });

  it("loads a chosen file with its tag and name", async () => {
    const { user, calls } = await openVacancy();

    await user.upload(picker(), fileOf("senior_python-developer_2026.pdf"));

    expect(await loadedFrom("senior_python-developer_2026.pdf")).toBeInTheDocument();
    expect(textArea()).toHaveValue(answer.text);
    expect(nameInput()).toHaveValue("senior python develo");
    expect(calls).toEqual(["POST /api/files/text"]);
    expect(screen.queryByText("Edited")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Upload a file" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("marks a change of the loaded text as edited", async () => {
    await openVacancy();
    drop(fileOf("vacancy.txt"));
    await loadedFrom("vacancy.txt");

    type(`${answer.text} More.`);
    expect(screen.getByText("Edited")).toBeInTheDocument();

    type(answer.text);
    expect(screen.queryByText("Edited")).not.toBeInTheDocument();
  });

  it("loads a dropped file, only the first of several", async () => {
    const { calls } = await openVacancy();

    drop(fileOf("first.txt"), fileOf("second.txt"));

    expect(await loadedFrom("first.txt")).toBeInTheDocument();
    expect(calls).toHaveLength(1);
  });

  it("shows where a dragged file can be dropped", async () => {
    await openVacancy();
    const files = { dataTransfer: { types: ["Files"] } };

    expect(fireEvent.dragOver(textArea(), files)).toBe(false);
    expect(editor()).toHaveClass("border-dashed");

    // jsdom has no DragEvent, so the element the drag moves to is set by hand.
    const leave = createEvent.dragLeave(textArea(), files);
    Object.defineProperty(leave, "relatedTarget", { value: nameInput() });
    fireEvent(textArea(), leave);
    expect(editor()).toHaveClass("border-dashed");

    fireEvent.dragLeave(editor(), files);
    expect(editor()).not.toHaveClass("border-dashed");

    fireEvent.dragOver(textArea(), files);
    fireEvent.drop(textArea(), { dataTransfer: { types: ["Files"], files: [] } });
    expect(editor()).not.toHaveClass("border-dashed");
  });

  it("leaves dragged text to the text area", async () => {
    await openVacancy();
    const text = { dataTransfer: { types: ["text/plain"], files: [] } };

    expect(fireEvent.dragOver(textArea(), text)).toBe(true);
    expect(fireEvent.drop(textArea(), text)).toBe(true);
    expect(editor()).not.toHaveClass("border-dashed");
  });

  it.each([
    ["an unsupported format", fileOf("cv.rtf"), "cv.rtf: Format not supported."],
    ["a too large file", fileOf("big.txt", 1_048_577), "big.txt: Larger than 1 MB."],
  ])("shows the problem of %s and leaves the text", async (_case, file, message) => {
    const { calls } = await openVacancy();
    type("My text");

    drop(file);

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(textArea()).toHaveValue("My text");
    expect(calls).toEqual([]);
  });

  it.each([
    ["text_too_short", "Too short.", "empty.txt: No text found."],
    ["unreadable_file", "The file is damaged.", "The file is damaged."],
  ])("shows the refusal %s of the server", async (code, message, shown) => {
    await openVacancy();
    serveFileText(() => HttpResponse.json({ detail: { code, message } }, { status: 422 }));

    drop(fileOf("empty.txt"));

    expect(await screen.findByRole("alert")).toHaveTextContent(shown);
    expect(screen.getByRole("alert").textContent).toBe(shown);
    expect(textArea()).toHaveValue("");
  });

  it("drops the problem once a file is loaded", async () => {
    await openVacancy();
    drop(fileOf("cv.rtf"));
    await screen.findByRole("alert");

    drop(fileOf("vacancy.txt"));

    await loadedFrom("vacancy.txt");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("replaces another text once confirmed", async () => {
    const { user } = await openVacancy();
    type("My own text");

    drop(fileOf("vacancy.txt"));

    expect(await replaceDialog()).toHaveAccessibleDescription(
      "The text from vacancy.txt will replace what is in the field now.",
    );
    // Behind the dialog the fields have no role.
    expect(screen.getByDisplayValue("My own text")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Replace text" }));

    await waitFor(() => expect(textArea()).toHaveValue(answer.text));
    expect(screen.getByText("Loaded from vacancy.txt")).toBeInTheDocument();
  });

  it("replaces another text on Enter", async () => {
    const { user } = await openVacancy();
    type("My own text");
    drop(fileOf("vacancy.txt"));
    await replaceDialog();
    await focusInDialog();

    await user.keyboard("{Enter}");

    await waitFor(() => expect(textArea()).toHaveValue(answer.text));
  });

  it("changes nothing when the replacement is declined", async () => {
    const { user } = await openVacancy();
    type("My own text");

    drop(fileOf("vacancy.txt"));
    await replaceDialog();
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(textArea()).toHaveValue("My own text");
    expect(nameInput()).toHaveValue("");
    expect(screen.queryByText("Loaded from vacancy.txt")).not.toBeInTheDocument();
  });

  it.each([
    ["a blank field", " \n "],
    ["the same text", answer.text],
  ])("does not ask with %s", async (_case, text) => {
    await openVacancy();
    type(text);

    drop(fileOf("vacancy.txt"));

    expect(await loadedFrom("vacancy.txt")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("asks about a text typed while the file was read", async () => {
    await openVacancy();
    const held = holdAnswer(() => HttpResponse.json(answer));
    serveFileText(held.answer);
    drop(fileOf("vacancy.txt"));

    type("Typed meanwhile");
    held.release();

    expect(await replaceDialog()).toBeInTheDocument();
  });

  it("loads a text over the limit in full", async () => {
    await openVacancy();
    const long = "a".repeat(config.max_text_chars + 5);
    serveFileText(() => HttpResponse.json(buildFileText({ text: long })));

    drop(fileOf("long.txt"));

    await loadedFrom("long.txt");
    expect(textArea()).toHaveValue(long);
  });

  it("removes the file and keeps the text", async () => {
    const { user } = await openVacancy();
    drop(fileOf("vacancy.txt"));
    await loadedFrom("vacancy.txt");

    await user.click(screen.getByRole("button", { name: "Remove file" }));

    expect(await screen.findByText("File removed, the text stays")).toBeInTheDocument();
    expect(screen.queryByText("Loaded from vacancy.txt")).not.toBeInTheDocument();
    expect(textArea()).toHaveValue(answer.text);
    expect(screen.getByRole("button", { name: "Upload a file" })).toBeInTheDocument();
  });

  it("does nothing when the file dialog gives no file", async () => {
    const { calls } = await openVacancy();

    fireEvent.change(picker(), { target: { files: [] } });

    expect(calls).toEqual([]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("drops a file that is read only after the extraction has started", async () => {
    const { user } = await openVacancy();
    const file = holdAnswer(() => HttpResponse.json(answer));
    const extraction = holdAnswer(() => HttpResponse.json(buildRequirements()));
    serveExtraction({ config, extract: extraction.answer });
    serveFileText(file.answer);
    const typed = "A vacancy typed by hand that is long enough to be extracted.";
    type(typed);
    drop(fileOf("vacancy.txt"));
    await user.click(screen.getByRole("button", { name: "Extract requirements" }));
    await screen.findByRole("button", { name: "Extracting requirements" });

    file.release();
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(textArea()).toHaveValue(typed);
  });

  it("takes no file while the requirements are extracted", async () => {
    serveExtraction({ config, session: buildSession({ extracting: true }) });
    const calls = serveFileText();
    renderApp("/s/session-1/vacancy");
    await screen.findByRole("textbox", { name: "Vacancy text" });

    drop(fileOf("vacancy.txt"));

    expect(screen.getByRole("button", { name: "Upload a file" })).toBeDisabled();
    expect(calls).toEqual([]);
  });
});

describe("a file that is read too late", () => {
  const LEFT = "vacancy.txt was not loaded because you left the step";
  const typed = "Typed by hand";
  const anyToast = () => document.querySelector("[data-sonner-toast]");
  const settled = () => new Promise((resolve) => setTimeout(resolve, 50));

  /** The step with a typed text and a file being read; the other steps are open. */
  async function reading(answerOf: () => Response = () => HttpResponse.json(answer)) {
    serveExtraction({ config, session: buildSession({ has_vacancy: true, requirement_count: 1 }) });
    server.use(http.get("/api/sessions/session-1/requirements", () => HttpResponse.json(buildRequirements())));
    const held = holdAnswer(answerOf);
    serveFileText(held.answer);
    const app = renderApp("/s/session-1/vacancy");
    await screen.findByRole("textbox", { name: "Vacancy text" });
    await waitFor(() => expect(textArea()).not.toHaveValue(""));
    type(typed);
    drop(fileOf("vacancy.txt"));
    const go = async (step: string) => app.user.click(screen.getByRole("link", { name: step }));
    return { ...app, held, go };
  }

  it.each([
    ["is read", () => HttpResponse.json(answer)],
    ["cannot be read", () => HttpResponse.error()],
  ])("is left out with a toast when it %s after the step was left", async (_case, answerOf) => {
    const { held, go } = await reading(answerOf);
    await go("Requirements");

    held.release();

    expect(await screen.findByText(LEFT)).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await go("Vacancy");
    expect(textArea()).toHaveValue(typed);
  });

  it("is left out when the step is left with the question open", async () => {
    const { user, held, go } = await reading();
    held.release();
    await replaceDialog();
    // The page behind the question cannot be clicked; the browser's Back works.
    fireEvent.click(screen.getByRole("link", { name: "Requirements", hidden: true }));

    await user.click(screen.getByRole("button", { name: "Replace text" }));

    expect(await screen.findByText(LEFT)).toBeInTheDocument();
    await go("Vacancy");
    expect(textArea()).toHaveValue(typed);
  });

  it("gives way to a file chosen after it", async () => {
    await openVacancy();
    const slow = holdAnswer(() => HttpResponse.json(buildFileText({ text: "Slow" })));
    serveFileText(slow.answer);
    drop(fileOf("slow.txt"));
    serveFileText(() => HttpResponse.json(answer));

    drop(fileOf("fast.txt"));
    await loadedFrom("fast.txt");
    slow.release();
    await settled();

    expect(textArea()).toHaveValue(answer.text);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(anyToast()).toBeNull();
  });

  it("says nothing in a new screening", async () => {
    const { user, held, currentPath } = await reading();
    serveSession({ session: buildSession({ session_id: "session-2" }) });
    server.use(
      http.delete("/api/sessions/session-1", () => new HttpResponse(null, { status: 204 })),
      http.post("/api/sessions", () => HttpResponse.json(buildSessionCreated({ session_id: "session-2" }))),
    );
    await user.click(screen.getByRole("button", { name: "New screening" }));
    await user.click(await screen.findByRole("button", { name: "Delete and start new" }));
    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));

    held.release();
    await settled();

    expect(anyToast()).toBeNull();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("does not change a question that is already open", async () => {
    const { user, held } = await reading();
    await user.click(screen.getByRole("button", { name: "New screening" }));
    held.release();
    await settled();

    expect(screen.getByRole("alertdialog")).toHaveAccessibleName("Start a new screening?");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(await replaceDialog()).toBeInTheDocument();
  });

  it("is loaded as usual under StrictMode", async () => {
    serveExtraction({ config });
    serveFileText(() => HttpResponse.json(answer));
    renderApp("/s/session-1/vacancy", { strict: true });
    await screen.findByRole("textbox", { name: "Vacancy text" });

    drop(fileOf("vacancy.txt"));

    expect(await loadedFrom("vacancy.txt")).toBeInTheDocument();
  });
});
