import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, onTestFinished } from "vitest";
import { focusInDialog, holdEnter } from "@/test/dialogs";
import { captureDownloads } from "@/test/downloads";
import { buildCandidate, buildEvaluationStatus, buildRequirements, buildResults } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import {
  boardConfig,
  card,
  cardButton,
  cardTexts,
  cloud,
  column,
  docker,
  openRequirements,
  python,
  requirement,
  sql,
} from "@/test/requirements-page";
import { server } from "@/test/server";
import { serveRequirements } from "@/test/session-backend";

const RUNNING_BODY =
  "Keep evaluating to get results for the current requirements first; this change is not applied. Or stop now and edit: finished ratings stay and no more tokens are spent.";
const RATING_TITLE = "Candidates will need a new evaluation";
const RATING_BODY =
  "This change adds something that has not been rated yet. Only the missing ratings will be requested. Download the current results first if you need them.";

const running = buildEvaluationStatus({ running: true, done: 7, pending: 9, processing: 3, failed: 1 });
const evaluated = buildEvaluationStatus({ done: 1 });
const results = buildResults({ evaluated: [buildCandidate()] });
const question = () => screen.queryByRole("alertdialog");

type User = Awaited<ReturnType<typeof openRequirements>>["user"];

async function add(user: User, name: string) {
  await user.click(within(column(name)).getByRole("button", { name: "+ Add requirement" }));
  await user.type(screen.getByRole("textbox", { name: "Requirement text" }), "Kafka");
  await user.click(screen.getByRole("button", { name: "Add" }));
}

async function edit(user: User, text: string) {
  await user.click(cardButton(text, "Edit"));
  await user.type(screen.getByRole("textbox", { name: "Requirement text" }), " more");
  await user.click(screen.getByRole("button", { name: "Save" }));
}

const editor = () => screen.queryByRole("dialog");
/** Sends the text of the open requirement dialog again. */
const submitAgain = async (user: User) =>
  user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /^(Add|Save)$/ }));

async function remove(user: User, text: string) {
  await user.click(cardButton(text, "Delete"));
  await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete" }));
}

/** The paths asked for, inside the session. */
function watchReads() {
  const reads: string[] = [];
  const listener = ({ request }: { request: Request }) => {
    if (request.method === "GET") reads.push(new URL(request.url).pathname.split("/").slice(4).join("/"));
  };
  server.events.on("request:start", listener);
  onTestFinished(() => server.events.removeListener("request:start", listener));
  return reads;
}

describe("useRequirementChange", () => {
  it("asks before stopping a running evaluation, and does nothing when declined", async () => {
    const { user, calls } = await openRequirements({ evaluation: running, results });

    await add(user, "Must have");

    const dialog = await screen.findByRole("alertdialog", { name: "Evaluation is running: 7 of 20 done" });
    expect(dialog).toHaveAccessibleDescription(RUNNING_BODY);
    expect(within(dialog).queryByRole("button", { name: "Download CSV" })).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Keep evaluating" }));

    await waitFor(() => expect(question()).not.toBeInTheDocument());
    expect(calls).toEqual([]);
    expect(within(editor() as HTMLElement).getByRole("textbox")).toHaveValue("Kafka");
  });

  it("applies the change after stop and edit, with one question only", async () => {
    const { user, calls } = await openRequirements({ evaluation: running });

    await edit(user, cloud.text);
    await user.click(await screen.findByRole("button", { name: "Stop and edit" }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(question()).not.toBeInTheDocument();
  });

  it.each([
    ["Stop and edit", 1],
    ["Keep evaluating", 0],
  ])("keeps the answer %s when the evaluation ends meanwhile", async (button, sent) => {
    const { user, state, calls, queryClient } = await openRequirements({ evaluation: running });

    await add(user, "Critical");
    await screen.findByRole("alertdialog");
    state.evaluation = buildEvaluationStatus({ done: 20 });
    await queryClient.invalidateQueries();
    await user.click(screen.getByRole("button", { name: button }));

    await waitFor(() => expect(queryClient.isMutating()).toBe(0));
    expect(calls).toHaveLength(sent);
    expect(question()).not.toBeInTheDocument();
  });

  it.each([
    ["asks about the new rating, not about a running evaluation,", docker, false, RATING_TITLE],
    ["asks nothing more, the card that moves up being rated meanwhile,", docker, true, null],
  ])("%s when the evaluation ends before the deletion is confirmed", async (_case, deleted, rated, title) => {
    const { user, state, calls, queryClient } = await openRequirements({ evaluation: running, results });
    await user.click(cardButton(deleted.text, "Delete"));
    state.evaluation = evaluated;
    state.requirements = buildRequirements({ items: [python, sql, docker, { ...cloud, rated }] });
    await queryClient.invalidateQueries();

    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete" }));

    if (title) expect(await screen.findByRole("alertdialog")).toHaveAccessibleName(title);
    else await waitFor(() => expect(calls).toHaveLength(1));
  });

  it.each([
    ["adding above the line", (user: User) => add(user, "Must have")],
    ["editing an included requirement", (user: User) => edit(user, python.text)],
    ["a deletion that promotes an unrated requirement", (user: User) => remove(user, docker.text)],
  ])("asks before %s, when candidates are evaluated", async (_case, act) => {
    const downloads = captureDownloads();
    server.use(http.get("/api/sessions/session-1/results.csv", () => HttpResponse.text("csv")));
    const { user, calls } = await openRequirements({ evaluation: evaluated, results });

    await act(user);
    const dialog = await screen.findByRole("alertdialog", { name: RATING_TITLE });
    expect(dialog).toHaveAccessibleDescription(RATING_BODY);
    await user.click(await within(dialog).findByRole("button", { name: "Download CSV" }));
    await waitFor(() => expect(downloads).toHaveLength(1));
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));

    expect(calls).toEqual([]);

    // An addition and an edit keep their dialog with the text.
    if (editor()) await submitAgain(user);
    else await act(user);
    await user.click(await screen.findByRole("button", { name: "Apply change" }));

    await waitFor(() => expect(calls).toHaveLength(1));
    await waitFor(() => expect(editor()).not.toBeInTheDocument());
  });

  it("closes only the question on Escape", async () => {
    const { user, calls } = await openRequirements({ evaluation: evaluated, results });
    await edit(user, python.text);
    await focusInDialog(RATING_TITLE);

    await user.keyboard("{Escape}");

    await waitFor(() => expect(question()).not.toBeInTheDocument());
    const text = within(await screen.findByRole("dialog")).getByRole("textbox");
    expect(text).toHaveValue(`${python.text} more`);
    await waitFor(() => expect(text).toHaveFocus());
    expect(calls).toEqual([]);
  });

  it.each([
    [
      "an error of the server",
      () => HttpResponse.json({ detail: { code: "gone", message: "It is gone." } }, { status: 409 }),
      "It is gone.",
    ],
    ["no answer", () => HttpResponse.error(), "Cannot reach the server. Check that the backend is running."],
  ])("shows %s in the dialog of an addition and of an edit, without a toast", async (_case, failure, message) => {
    const { user, state } = await openRequirements();
    state.failure = failure;

    for (const act of [() => add(user, "Critical"), () => edit(user, python.text)]) {
      await act();
      expect(await within(editor() as HTMLElement).findByRole("alert")).toHaveTextContent(message);
      expect(screen.getAllByText(message)).toHaveLength(1);
      await user.click(screen.getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(editor()).not.toBeInTheDocument());
    }
  });

  const rated = requirement(5, "nice_to_have", "Rated", { included: false, rated: true });

  it.each([
    ["adding below the line", (user: User) => add(user, "Critical")],
    ["editing a requirement below the line", (user: User) => edit(user, rated.text)],
    ["a deletion that promotes a rated requirement", (user: User) => remove(user, docker.text)],
    ["a deletion that promotes nothing", (user: User) => remove(user, sql.text)],
  ])("does not ask before %s", async (_case, act) => {
    const { user, calls } = await openRequirements({
      evaluation: evaluated,
      requirements: buildRequirements({ items: [python, sql, docker, rated] }),
    });

    await act(user);

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(question()).not.toBeInTheDocument();
  });

  it("does not ask when no candidate is evaluated", async () => {
    const { user, calls } = await openRequirements({ evaluation: buildEvaluationStatus({ failed: 2 }) });

    await add(user, "Must have");

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(question()).not.toBeInTheDocument();
  });

  it("waits for the state of the evaluation before a change", async () => {
    const { calls, session } = serveRequirements({ config: boardConfig() });
    const held = holdAnswer(() => HttpResponse.json(running));
    server.use(http.get(`/api/sessions/${session.session_id}/evaluation`, held.answer));
    const { user } = renderApp(`/s/${session.session_id}/requirements`);
    await screen.findByRole("heading", { level: 2, name: "Critical" });

    await add(user, "Must have");
    expect(calls).toEqual([]);
    held.release();

    expect(await screen.findByRole("alertdialog", { name: /Evaluation is running/ })).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("sends nothing and says why when the state of the evaluation cannot be read", async () => {
    const { calls, session } = serveRequirements({
      config: boardConfig(),
      requirements: buildRequirements({ items: [python, docker] }),
    });
    server.use(http.get(`/api/sessions/${session.session_id}/evaluation`, () => HttpResponse.error()));
    const { user, queryClient } = renderApp(`/s/${session.session_id}/requirements`);
    await screen.findByRole("heading", { level: 2, name: "Critical" });
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    const message = "Cannot reach the server. Check that the backend is running.";

    await add(user, "Must have");

    expect(await within(editor() as HTMLElement).findByRole("alert")).toHaveTextContent(message);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await remove(user, python.text);
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it.each([
    ["requirements_changed", "The requirements have changed. Try again."],
    ["last_requirement", "The last requirement cannot be deleted."],
  ])("shows the message of %s and loads the list again", async (code, message) => {
    const { user, state } = await openRequirements();
    state.failure = () => HttpResponse.json({ detail: { code, message } }, { status: 409 });
    state.requirements = buildRequirements({ items: [sql] });

    await remove(user, python.text);

    expect(await screen.findByText(message)).toBeInTheDocument();
    await waitFor(() => expect(cardTexts("Critical")).toEqual([sql.text]));
    expect(screen.queryByText("Requirement deleted")).not.toBeInTheDocument();
  });

  it.each([
    ["a new requirement", (user: User) => add(user, "Critical"), true],
    ["a new text", (user: User) => edit(user, python.text), false],
  ])("puts the answer in place and refreshes what %s changes", async (_case, act, countChanges) => {
    const { user, state, calls } = await openRequirements();
    const kafka = requirement(9, "must_have", "Kafka");
    const items = state.requirements.items;
    state.answer = buildRequirements({ items: countChanges ? [...items, kafka] : items });
    const reads = watchReads();

    await act(user);

    await waitFor(() => expect(calls).toHaveLength(1));
    await waitFor(() => expect(reads).toContain("evaluation"));
    expect(reads).toContain("results");
    expect(reads).not.toContain("requirements");
    await waitFor(() => expect(reads.includes("")).toBe(countChanges));
    if (countChanges) expect(card(kafka.text)).toBeInTheDocument();
  });
});

describe("Enter in the questions of a change", () => {
  it("applies a change that needs a new evaluation", async () => {
    const { user, calls } = await openRequirements({ evaluation: evaluated, results });

    await add(user, "Must have");
    await focusInDialog(RATING_TITLE);
    await user.keyboard("{Enter}");

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(question()).not.toBeInTheDocument();
  });

  it("keeps a running evaluation and does not apply the change", async () => {
    const { user, calls } = await openRequirements({ evaluation: running });

    await add(user, "Must have");
    await focusInDialog(/^Evaluation is running/);
    await user.keyboard("{Enter}");

    await waitFor(() => expect(question()).not.toBeInTheDocument());
    expect(calls).toEqual([]);
  });

  it("keeps a running evaluation also when a delete was confirmed with Enter", async () => {
    const { user, calls } = await openRequirements({ evaluation: running });

    await user.click(cardButton(sql.text, "Delete"));
    await focusInDialog("Delete this requirement?");
    await user.keyboard("{Enter}");
    await focusInDialog(/^Evaluation is running/);
    await user.keyboard("{Enter}");

    await waitFor(() => expect(question()).not.toBeInTheDocument());
    expect(calls).toEqual([]);
  });

  it("leaves the question open when Enter is held on Add", async () => {
    const { user, calls } = await openRequirements({
      evaluation: evaluated,
      results: buildResults({ evaluated: [] }),
    });
    await user.click(within(column("Must have")).getByRole("button", { name: "+ Add requirement" }));
    await user.type(screen.getByRole("textbox", { name: "Requirement text" }), "Kafka");
    screen.getByRole("button", { name: "Add" }).focus();

    await holdEnter();

    expect(screen.getByRole("alertdialog", { name: RATING_TITLE })).toBeInTheDocument();
    expect(calls).toEqual([]);
  });
});
