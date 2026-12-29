import { createEvent, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { focusInDialog } from "@/test/dialogs";
import { captureDownloads } from "@/test/downloads";
import { buildCandidate, buildEvaluationStatus, buildResults, buildResume } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import { openResumes, resumesConfig, row, rows } from "@/test/resumes-page";
import { server } from "@/test/server";
import { serveResumes } from "@/test/session-backend";

const pending = buildResume({ id: 1, filename: "pending.pdf" });
const processing = buildResume({ id: 2, filename: "processing.pdf", status: "processing" });
const done = buildResume({ id: 3, filename: "done.pdf", status: "done", shortened: true });
const failed = buildResume({ id: 4, filename: "failed.pdf", status: "failed", error: "The provider failed." });
const dropZone = () => screen.getByRole("button", { name: /^Drop files here/ });
const picker = () => screen.getByLabelText<HTMLInputElement>("Resume files");
const button = (name: string) => screen.getByRole("button", { name });
/** The evaluation buttons, in their order. */
const offered = () =>
  screen
    .getAllByRole("button", { name: /^(To results|Re-evaluate all|Evaluate|See progress)/ })
    .map((b) => b.textContent);
const noButton = (name: string | RegExp) => expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();

describe("ResumesPage", () => {
  it("has a drop zone that says what it takes", async () => {
    await openResumes();

    expect(screen.getByRole("heading", { level: 1, name: "Add resumes" })).toBeInTheDocument();
    expect(
      screen.getByText("Drop several files at once. You can add more later, only new ones will be evaluated."),
    ).toBeInTheDocument();
    expect(dropZone()).toHaveTextContent("Drop files here or choose them");
    expect(dropZone()).toHaveTextContent("DOCX, PDF, TXT, up to 1.9 MB and 20 characters each");
    expect(screen.queryByRole("heading", { name: "Resumes" })).not.toBeInTheDocument();
    expect(button("Evaluate resumes")).toBeDisabled();
  });

  it("takes several chosen files", async () => {
    const { user } = await openResumes();
    const opened = vi.spyOn(picker(), "click");

    await user.click(dropZone());
    expect(opened).toHaveBeenCalledOnce();
    expect(picker()).toHaveAttribute("accept", ".docx,.pdf,.txt");
    expect(picker().multiple).toBe(true);
    const files = [new File(["a"], "a.txt"), new File(["b"], "b.txt")];
    await user.upload(picker(), files);

    expect(await screen.findByText("2 added")).toBeInTheDocument();
    expect(picker().value).toBe("");
  });

  it("shows where dragged files can be dropped", async () => {
    await openResumes();
    const files = { dataTransfer: { types: ["Files"] } };

    fireEvent.dragOver(dropZone(), files);
    expect(dropZone()).toHaveClass("bg-accent-soft");

    const leave = createEvent.dragLeave(dropZone(), files);
    Object.defineProperty(leave, "relatedTarget", { value: document.body });
    fireEvent(dropZone(), leave);

    expect(dropZone()).not.toHaveClass("bg-accent-soft");
  });

  it("lists the resumes with their states", async () => {
    await openResumes({ resumes: [pending, processing, done, failed] });

    expect(screen.getByRole("heading", { level: 2, name: "Resumes" })).toBeInTheDocument();
    expect(screen.getByText("4 of 5")).toBeInTheDocument();
    expect(rows()).toHaveLength(4);
    expect(within(row("pending.pdf")).getByText("Ready")).toBeInTheDocument();
    expect(within(row("processing.pdf")).getByText("Evaluating")).toBeInTheDocument();
    expect(within(row("done.pdf")).getByText("Evaluated")).toBeInTheDocument();
    expect(within(row("done.pdf")).getByText("Shortened to 20 characters")).toBeInTheDocument();
    expect(within(row("pending.pdf")).queryByText(/Shortened/)).not.toBeInTheDocument();
    expect(within(row("failed.pdf")).getByTitle("The provider failed.")).toHaveTextContent("Evaluation failed");
    expect(within(row("processing.pdf")).getByRole("button", { name: "Remove" })).toBeDisabled();
    expect(within(row("pending.pdf")).getByRole("button", { name: "Remove" })).toBeEnabled();
  });

  it("puts the rows of this browser before the stored resumes", async () => {
    await openResumes({ resumes: [pending] });

    fireEvent.drop(dropZone(), { dataTransfer: { files: [new File(["x"], "cv.rtf")], types: ["Files"] } });

    await screen.findByText("Format not supported");
    expect(rows().map((item) => item.textContent)).toEqual([
      expect.stringContaining("cv.rtf"),
      expect.stringContaining("pending.pdf"),
    ]);
  });

  it("offers to try again when the list cannot be loaded", async () => {
    const { session, state } = serveResumes({ config: resumesConfig(), resumes: [pending] });
    const path = `/api/sessions/${session.session_id}/resumes`;
    server.use(http.get(path, () => new HttpResponse("Bad gateway", { status: 502 })));
    const { user } = renderApp(`/s/${session.session_id}/resumes`);

    expect(await screen.findByRole("alert")).toHaveTextContent("The server gave an unexpected answer.");
    server.use(http.get(path, () => HttpResponse.json(state.resumes)));
    await user.click(button("Try again"));

    expect(await screen.findByText(pending.filename)).toBeInTheDocument();
  });
});

describe("removing a resume", () => {
  it.each([pending, failed])("removes a $status one without a question", async (resume) => {
    const { user, calls } = await openResumes({ resumes: [resume] });

    await user.click(button("Remove"));

    await waitFor(() => expect(rows()).toHaveLength(0));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(calls).toEqual([[`DELETE resumes/${resume.id}`, null]]);
  });

  it("asks before an evaluated one is removed", async () => {
    const { user, calls } = await openResumes({ resumes: [done] });

    await user.click(button("Remove"));
    const dialog = await screen.findByRole("alertdialog", { name: "Remove done.pdf?" });
    expect(dialog).toHaveAccessibleDescription("The candidate's score will be lost.");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(calls).toEqual([]);

    await user.click(button("Remove"));
    await focusInDialog("Remove done.pdf?");
    await user.keyboard("{Enter}");

    await waitFor(() => expect(rows()).toHaveLength(0));
    expect(calls).toHaveLength(1);
  });

  it.each([
    ["the next resume", [pending, failed], () => button(failed.filename)],
    ["the drop zone when none is left", [pending], dropZone],
  ])("moves the focus to %s", async (_case, resumes, next) => {
    const { user } = await openResumes({ resumes });

    await user.click(within(row(pending.filename)).getByRole("button", { name: "Remove" }));

    await waitFor(() => expect(next()).toHaveFocus());
    expect(row(pending.filename)).toBeUndefined();
  });

  it("says why a resume cannot be removed, and loads the list again", async () => {
    const { user, state } = await openResumes({ resumes: [pending] });
    state.failure = () =>
      HttpResponse.json(
        { detail: { code: "resume_processing", message: "The resume is being evaluated." } },
        { status: 409 },
      );
    state.resumes = [{ ...pending, status: "processing" }];

    await user.click(button("Remove"));

    expect(await screen.findByText("The resume is being evaluated.")).toBeInTheDocument();
    await waitFor(() => expect(button("Remove")).toBeDisabled());
  });
});

describe("the evaluation buttons", () => {
  it.each([
    ["one resume waits", [pending, done], "Evaluate 1 resume", ["To results", "Re-evaluate all"]],
    ["a resume failed", [failed, done, pending], "Evaluate 2 resumes", ["To results", "Re-evaluate all"]],
    ["nobody is evaluated yet", [pending, failed], "Evaluate 2 resumes", []],
  ])("starts the evaluation when %s", async (_case, resumes, name, others) => {
    const { user, calls, state, currentPath } = await openResumes({ resumes });
    expect(offered()).toEqual([...others, name]);
    const before = state.reads.evaluation;

    await user.click(button(name));

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/results"));
    expect(calls).toEqual([["POST evaluation", { restart: false }]]);
    expect(state.reads.evaluation).toBeGreaterThan(before);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("leads to the progress of a running evaluation", async () => {
    const evaluation = buildEvaluationStatus({ running: true, pending: 1 });
    const { user, calls, currentPath } = await openResumes({ resumes: [pending], evaluation });
    noButton(/^Evaluate/);

    await user.click(button("See progress"));

    expect(currentPath()).toBe("/s/session-1/results");
    expect(calls).toEqual([]);
  });

  it("leads to the results when everyone is evaluated", async () => {
    const { user, calls, currentPath } = await openResumes({ resumes: [done] });
    noButton(/^Evaluate/);

    await user.click(button("To results"));

    expect(currentPath()).toBe("/s/session-1/results");
    expect(calls).toEqual([]);
  });

  it("leads to the results next to a new resume", async () => {
    const { user, calls, currentPath } = await openResumes({ resumes: [done, pending] });

    await user.click(button("To results"));

    expect(currentPath()).toBe("/s/session-1/results");
    expect(calls).toEqual([]);
  });

  it("evaluates everyone again next to a new resume, after a question", async () => {
    const { user, calls } = await openResumes({ resumes: [done, pending] });

    await user.click(button("Re-evaluate all"));
    const dialog = await screen.findByRole("alertdialog", { name: "Evaluate everyone again?" });
    expect(calls).toEqual([]);
    await user.click(within(dialog).getByRole("button", { name: "Re-evaluate all" }));

    await waitFor(() => expect(calls).toEqual([["POST evaluation", { restart: true }]]));
  });

  it("asks before it evaluates everyone again, with Enter on Cancel", async () => {
    const downloads = captureDownloads();
    server.use(http.get("/api/sessions/session-1/results.csv", () => HttpResponse.text("csv")));
    const results = buildResults({ evaluated: [buildCandidate()] });
    const { user, calls, currentPath } = await openResumes({ resumes: [done], results });

    await user.click(button("Re-evaluate all"));
    const dialog = await screen.findByRole("alertdialog", { name: "Evaluate everyone again?" });
    expect(dialog).toHaveAccessibleDescription(
      "All current scores will be deleted now and every resume will be sent to the model again.",
    );
    await user.click(await within(dialog).findByRole("button", { name: "Download CSV" }));
    await waitFor(() => expect(downloads).toHaveLength(1));
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await user.click(button("Re-evaluate all"));
    await focusInDialog("Evaluate everyone again?");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(calls).toEqual([]);

    await user.click(button("Re-evaluate all"));
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Re-evaluate all" }));

    await waitFor(() => expect(currentPath()).toBe("/s/session-1/results"));
    expect(calls).toEqual([["POST evaluation", { restart: true }]]);
  });

  it("stays and says why when the evaluation cannot start", async () => {
    const { user, state, currentPath } = await openResumes({ resumes: [pending] });
    state.failure = () =>
      HttpResponse.json(
        { detail: { code: "no_included_requirements", message: "No requirement is included." } },
        { status: 409 },
      );

    await user.click(button("Evaluate 1 resume"));

    expect(await screen.findByText("No requirement is included.")).toBeInTheDocument();
    expect(currentPath()).toBe("/s/session-1/resumes");
  });

  it("waits for the list before it offers anything", async () => {
    const { session } = serveResumes({ config: resumesConfig() });
    const held = holdAnswer(() => HttpResponse.json([pending]));
    server.use(http.get(`/api/sessions/${session.session_id}/resumes`, held.answer));
    renderApp(`/s/${session.session_id}/resumes`);

    await screen.findByRole("button", { name: /^Drop files here/ });
    noButton(/^Evaluate/);
    held.release();

    expect(await screen.findByRole("button", { name: "Evaluate 1 resume" })).toBeInTheDocument();
  });
});
