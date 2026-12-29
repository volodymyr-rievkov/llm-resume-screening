import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { buildResume, buildSessionCreated } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { drop, fileOf, openResumes, row, rows, textOf } from "@/test/resumes-page";
import { server } from "@/test/server";
import { serveSession, sessionGone } from "@/test/session-backend";

const LONG = "Twenty characters!!!+ and more";
const refuse =
  (code: string, message: string, status = 422) =>
  () =>
    HttpResponse.json({ detail: { code, message } }, { status });

type Calls = [string, unknown][];
const sent = (calls: Calls) =>
  calls.filter(([name]) => name === "POST resumes").map(([, body]) => body as Record<string, unknown>);
const names = (calls: Calls) => sent(calls).map((body) => body.filename);
const toastOf = (text: string) => screen.findByText(text);
const anyToast = () => document.querySelector("[data-sonner-toast]");

describe("the upload queue", () => {
  it("sends files one at a time, in order", async () => {
    const { calls, state } = await openResumes();
    const held = holdAnswer(textOf("First"));
    state.texts.push(held.answer);

    drop(fileOf("a.txt"), fileOf("b.txt"));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(within(row("a.txt")).getByText("Reading")).toBeInTheDocument();
    expect(within(row("b.txt")).getByText("Reading")).toBeInTheDocument();
    held.release();

    expect(await toastOf("2 added")).toBeInTheDocument();
    expect(calls.map(([name]) => name)).toEqual(["POST files/text", "POST resumes", "POST files/text", "POST resumes"]);
    expect(sent(calls)[0]).toEqual({ filename: "a.txt", text: "First", shortened: false });
    expect(names(calls)).toEqual(["a.txt", "b.txt"]);
    expect(rows()).toHaveLength(2);
    expect(screen.queryByText("Reading")).not.toBeInTheDocument();
  });

  it("lets a second batch join the queue, with one summary for both", async () => {
    const { calls, state } = await openResumes();
    const held = holdAnswer(textOf("First"));
    state.texts.push(held.answer);
    drop(fileOf("a.txt"));
    await waitFor(() => expect(calls).toHaveLength(1));

    drop(fileOf("b.txt"), fileOf("c.txt"));
    expect(calls).toHaveLength(1);
    held.release();

    expect(await toastOf("3 added")).toBeInTheDocument();
    expect(names(calls)).toEqual(["a.txt", "b.txt", "c.txt"]);
    expect(document.querySelectorAll("[data-sonner-toast]")).toHaveLength(1);
  });

  it("shows a row for each outcome and sums them up", async () => {
    const { state, calls } = await openResumes();
    state.texts.push(textOf("Same"), textOf("Same"), textOf("Same"), textOf(LONG));

    drop(fileOf("ok.txt"), fileOf("copy.txt"), fileOf("copy2.txt"), fileOf("long.txt"), fileOf("cv.rtf"));

    expect(await toastOf("1 added, 2 duplicates, 1 rejected, 1 too long")).toBeInTheDocument();
    expect(within(row("copy.txt")).getByText("Same text as ok.txt")).toBeInTheDocument();
    expect(within(row("long.txt")).getByText("10 characters over")).toBeInTheDocument();
    expect(within(row("cv.rtf")).getByText("Format not supported")).toBeInTheDocument();
    expect(within(row("ok.txt")).getByText("Ready")).toBeInTheDocument();
    expect(names(calls)).toEqual(["ok.txt", "copy.txt", "copy2.txt"]);
  });

  it("names one duplicate in the singular", async () => {
    const { state } = await openResumes();
    state.texts.push(textOf("Same"), textOf("Same"));

    drop(fileOf("a.txt"), fileOf("a.txt"));

    expect(await toastOf("1 added, 1 duplicate")).toBeInTheDocument();
    expect(screen.getByText("Same text as a.txt")).toBeInTheDocument();
    expect(rows()).toHaveLength(2);
  });

  it.each([
    ["an unsupported format", fileOf("cv.rtf"), null, "Format not supported"],
    ["a too large file", fileOf("cv.txt", 2_000_001), null, "Larger than 1.9 MB"],
    ["a file without text", fileOf("cv.txt"), refuse("text_too_short", "Too short."), "No text found"],
    ["an unreadable file", fileOf("cv.txt"), refuse("unreadable_file", "Broken file."), "Broken file."],
  ])("rejects %s and does not send it", async (_case, file, answer, reason) => {
    const { state, calls } = await openResumes();
    if (answer) state.texts.push(answer);

    drop(file);

    expect(await toastOf("1 rejected")).toBeInTheDocument();
    expect(within(row(file.name)).getByText(reason)).toBeInTheDocument();
    expect(sent(calls)).toEqual([]);
  });

  it.each([
    ["no text", refuse("text_too_short", "Too short."), "No text found"],
    ["a full session", refuse("resume_limit_reached", "At most 5.", 409), "Limit of 5 resumes reached"],
    ["any other refusal", refuse("no_vacancy", "No vacancy yet.", 409), "No vacancy yet."],
    ["no answer", () => HttpResponse.error(), "Cannot reach the server. Check that the backend is running."],
  ])("rejects a resume the server refuses with %s, and goes on", async (_case, answer, reason) => {
    const { state } = await openResumes();
    state.add.push(answer);

    drop(fileOf("a.txt"), fileOf("b.txt"));

    expect(await toastOf("1 added, 1 rejected")).toBeInTheDocument();
    expect(within(row("a.txt")).getByText(reason)).toBeInTheDocument();
    expect(within(row("b.txt")).getByText("Ready")).toBeInTheDocument();
  });

  it("goes on after a file that cannot be read", async () => {
    const { state, calls } = await openResumes();
    state.texts.push(refuse("unreadable_file", "Broken file."));

    drop(fileOf("a.pdf"), fileOf("b.txt"));

    expect(await toastOf("1 added, 1 rejected")).toBeInTheDocument();
    expect(names(calls)).toEqual(["b.txt"]);
  });

  it("rejects the files past the limit in the middle of a batch", async () => {
    const resumes = [1, 2, 3, 4].map((id) => buildResume({ id, filename: `old${id}.txt` }));
    await openResumes({ resumes });

    drop(fileOf("a.txt"), fileOf("b.txt"), fileOf("c.txt"));

    expect(await toastOf("1 added, 2 rejected")).toBeInTheDocument();
    expect(within(row("b.txt")).getByText("Limit of 5 resumes reached")).toBeInTheDocument();
    expect(within(row("c.txt")).getByText("Limit of 5 resumes reached")).toBeInTheDocument();
    expect(screen.getByText("5 of 5")).toBeInTheDocument();
  });

  it("does nothing with an empty drop", async () => {
    const { calls } = await openResumes();

    drop();

    expect(calls).toEqual([]);
    expect(anyToast()).toBeNull();
    expect(rows()).toHaveLength(0);
  });

  it("dismisses a rejected row", async () => {
    const { user } = await openResumes();
    drop(fileOf("cv.rtf"));
    await toastOf("1 rejected");

    await user.click(within(row("cv.rtf")).getByRole("button", { name: "Dismiss" }));

    expect(rows()).toHaveLength(0);
    expect(screen.queryByRole("heading", { name: "Resumes" })).not.toBeInTheDocument();
  });

  it("goes on when the step is left, and keeps the rows", async () => {
    const { user, state, calls } = await openResumes();
    const held = holdAnswer(textOf(LONG));
    state.texts.push(held.answer);
    drop(fileOf("long.txt"), fileOf("b.txt"));
    await waitFor(() => expect(calls).toHaveLength(1));

    await user.click(screen.getByRole("link", { name: /Requirements/ }));
    server.use(http.get("/api/sessions/session-1/requirements", () => HttpResponse.json({ items: [] })));
    held.release();

    expect(await toastOf("1 added, 1 too long")).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: /Resumes/ }));
    expect(within(row("long.txt")).getByRole("button", { name: "Shorten" })).toBeInTheDocument();
    await waitFor(() => expect(within(row("b.txt")).getByText("Ready")).toBeInTheDocument());
  });
});

describe("an upload of a session that ends", () => {
  it.each([
    ["a file is read", "texts", 1],
    ["a resume is sent", "add", 2],
  ] as const)("writes nothing to a new screening started while %s", async (_case, point, requests) => {
    const { user, state, calls, currentPath } = await openResumes();
    const held = holdAnswer(textOf("Old"));
    state[point].push(held.answer);
    drop(fileOf("a.txt"), fileOf("b.txt"));
    await waitFor(() => expect(calls).toHaveLength(requests));
    server.use(
      http.delete("/api/sessions/session-1", () => new HttpResponse(null, { status: 204 })),
      http.post("/api/sessions", () => HttpResponse.json(buildSessionCreated({ session_id: "session-2" }))),
    );
    serveSession({ session: { ...state.session, session_id: "session-2" } });

    await user.click(screen.getByRole("button", { name: "New screening" }));
    await user.click(await screen.findByRole("button", { name: "Delete and start new" }));
    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));
    held.release();
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(calls).toHaveLength(requests);
    expect(anyToast()).toBeNull();
  });

  it("stops without a toast when the session has expired", async () => {
    const { state, calls } = await openResumes();
    state.add.push(sessionGone);

    drop(fileOf("a.txt"), fileOf("b.txt"));

    expect(await screen.findByRole("alertdialog", { name: "The session no longer exists" })).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(calls).toHaveLength(2);
    expect(anyToast()).toBeNull();
  });
});

describe("a resume over the limit", () => {
  const notice = (count: string) =>
    `${count} over the 20 character limit. Shortening removes the end of the text, so anything written there will not be counted.`;

  it("is not sent without consent", async () => {
    const { state, calls } = await openResumes();
    state.texts.push(textOf(LONG));

    drop(fileOf("long.txt"));

    expect(await toastOf("1 too long")).toBeInTheDocument();
    expect(sent(calls)).toEqual([]);
    expect(screen.getByText(notice("1 resume"))).toBeInTheDocument();
    expect(screen.getByText("1 resume will be skipped until you decide.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Shorten all" })).not.toBeInTheDocument();
  });

  it("counts characters as the server does, and sends a text at the limit", async () => {
    const { state, calls } = await openResumes();
    state.texts.push(textOf("😀".repeat(20)), textOf("😀".repeat(21)));

    drop(fileOf("a.txt"), fileOf("b.txt"));

    expect(await toastOf("1 added, 1 too long")).toBeInTheDocument();
    expect(names(calls)).toEqual(["a.txt"]);
    expect(within(row("b.txt")).getByText("1 character over")).toBeInTheDocument();
  });

  it("is shortened and sent", async () => {
    const { user, state, calls } = await openResumes();
    state.texts.push(textOf(LONG));
    drop(fileOf("long.txt"));
    await toastOf("1 too long");

    await user.click(screen.getByRole("button", { name: "Shorten" }));

    expect(await toastOf("1 added")).toBeInTheDocument();
    expect(sent(calls)).toEqual([{ filename: "long.txt", text: LONG.slice(0, 20), shortened: true }]);
    expect(within(row("long.txt")).getByText("Shortened to 20 characters")).toBeInTheDocument();
    expect(screen.queryByText(/will be skipped/)).not.toBeInTheDocument();
  });

  it("is shortened together with the others", async () => {
    const { user, state, calls } = await openResumes();
    state.texts.push(textOf(`a${LONG}`), textOf(`b${LONG}`));
    drop(fileOf("a.txt"), fileOf("b.txt"));
    await toastOf("2 too long");
    expect(screen.getByText(notice("2 resumes"))).toBeInTheDocument();
    expect(screen.getByText("2 resumes will be skipped until you decide.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Shorten all" }));

    expect(await toastOf("2 added")).toBeInTheDocument();
    expect(sent(calls).map((body) => [body.filename, body.shortened])).toEqual([
      ["a.txt", true],
      ["b.txt", true],
    ]);
  });

  it("is not added", async () => {
    const { user, state, calls } = await openResumes();
    state.texts.push(textOf(LONG));
    drop(fileOf("long.txt"));
    await toastOf("1 too long");

    await user.click(screen.getByRole("button", { name: "Do not add" }));

    expect(rows()).toHaveLength(0);
    expect(sent(calls)).toEqual([]);
    expect(screen.queryByText(/over the 20 character limit/)).not.toBeInTheDocument();
  });
});

describe("the focus after an action that removes its button", () => {
  const dropZone = () => screen.getByRole("button", { name: /^Drop files here/ });
  const inRow = (name: string, button: string) => within(row(name)).getByRole("button", { name: button });

  /** Two files over the limit and a rejected one. */
  async function withFiles() {
    const app = await openResumes();
    app.state.texts.push(textOf(LONG), textOf(`${LONG}!`));
    drop(fileOf("a.txt"), fileOf("b.txt"), fileOf("c.rtf"));
    await toastOf("1 rejected, 2 too long");
    return app;
  }

  it.each([
    ["Shorten", "a.txt", () => inRow("b.txt", "Shorten")],
    ["Do not add", "b.txt", () => inRow("c.rtf", "Dismiss")],
    ["Dismiss", "c.rtf", () => inRow("b.txt", "Shorten")],
  ])("goes on to another row after %s", async (button, name, next) => {
    const { user } = await withFiles();

    await user.click(inRow(name, button));

    expect(next()).toHaveFocus();
  });

  it("goes to the drop zone after Shorten all", async () => {
    const { user } = await withFiles();

    await user.click(screen.getByRole("button", { name: "Shorten all" }));

    expect(dropZone()).toHaveFocus();
  });

  it("goes to the drop zone after the last row", async () => {
    const { user } = await openResumes();
    drop(fileOf("c.rtf"));
    await toastOf("1 rejected");

    await user.click(inRow("c.rtf", "Dismiss"));

    expect(dropZone()).toHaveFocus();
  });
});
