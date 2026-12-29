import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import type { Candidate } from "@/api/types";
import { advance, useFakeClock } from "@/test/clock";
import { captureDownloads } from "@/test/downloads";
import {
  buildCandidate,
  buildEvaluationStatus,
  buildPendingCandidate,
  buildRatingView,
  buildRequirement,
  buildRequirements,
  buildResults,
  buildSession,
  buildVacancyText,
} from "@/test/factories";
import { renderApp } from "@/test/render";
import { openResults, serveResults, showResults } from "@/test/results-page";
import { server } from "@/test/server";
import { sessionGone } from "@/test/session-backend";

const GROUP_TITLES = ["All critical met", "Partly met", "Not met"];

const candidate = (rank: number, overrides: Partial<Candidate> = {}) =>
  buildCandidate({ resume_id: rank, filename: `candidate-${rank}.pdf`, rank, ...overrides });

const column = (name: string) => screen.getByRole("region", { name });
const cards = (scope: HTMLElement = document.body) =>
  within(scope).queryAllByRole("button", { name: /candidate-\d\.pdf/ });
const names = (scope: HTMLElement) => cards(scope).map((card) => card.textContent?.match(/candidate-\d\.pdf/)?.[0]);
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const noButton = (name: string | RegExp) => expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();

const running = buildEvaluationStatus({ running: true, pending: 1, processing: 1, done: 1 });
const none = buildResults({ evaluated: [] });
const noCritical = buildRequirements({ items: [buildRequirement({ category: "must_have" })] });
const excludedCritical = buildRequirements({
  items: [buildRequirement({ included: false }), buildRequirement({ id: 2, category: "must_have" })],
});

describe("a running evaluation whose state cannot be read", () => {
  const MESSAGE = "Cannot reach the server. Check that the backend is running. The progress may be out of date.";
  const spinner = () => document.querySelector("main .animate-spin");

  it("says so beside the last count until the server answers again", async () => {
    useFakeClock();
    const { base, state } = await openResults({ evaluation: running });
    expect(spinner()).not.toBeNull();
    server.use(http.get(`${base}/evaluation`, () => HttpResponse.error()));

    await advance(1_000);

    expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGE);
    expect(spinner()).toBeNull();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "1");

    server.use(http.get(`${base}/evaluation`, () => HttpResponse.json(state.evaluation)));
    await advance(1_000);

    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(spinner()).not.toBeNull();
  });

  it("leaves a session that is gone to its dialog", async () => {
    useFakeClock();
    const { base } = await openResults({ evaluation: running });
    server.use(http.get(`${base}/evaluation`, sessionGone));

    await advance(1_000);

    await screen.findByRole("alertdialog");
    expect(screen.queryByText("The progress may be out of date.", { exact: false })).not.toBeInTheDocument();
  });

  it("says nothing when nothing runs", async () => {
    const { base, queryClient } = await openResults({ evaluation: buildEvaluationStatus({ done: 1 }) });
    server.use(http.get(`${base}/evaluation`, () => HttpResponse.error()));

    await queryClient.refetchQueries({ queryKey: ["session"] });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("results step", () => {
  it("is titled with the vacancy name", async () => {
    await openResults({ vacancy: buildVacancyText({ name: "QA lead" }) });

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("QA lead");
  });

  it("is titled Results when the vacancy has no name", async () => {
    await openResults({ vacancy: buildVacancyText({ name: "" }) });

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Results");
  });

  it("keeps a very long vacancy name and file name whole", async () => {
    const name = "Senior".repeat(40);
    const filename = `${"resume".repeat(40)}.pdf`;

    await openResults({
      vacancy: buildVacancyText({ name }),
      results: buildResults({
        evaluated: [buildCandidate({ filename })],
        not_evaluated: [buildPendingCandidate({ filename: `x${filename}`, status: "failed", error: "Timed out." })],
      }),
    });

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(name);
    expect(screen.getByTitle(filename)).toHaveTextContent(filename);
    expect(screen.getByText(`x${filename}`)).toBeInTheDocument();
  });

  it("has three columns that say what they mean and how many they hold", async () => {
    await openResults({ results: buildResults({ evaluated: [candidate(1), candidate(2)] }) });

    expect(screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent)).toEqual(GROUP_TITLES);
    expect(column("All critical met")).toHaveTextContent("Every critical requirement is fully confirmed.");
    expect(column("Partly met")).toHaveTextContent("At least one critical requirement is only partly confirmed.");
    expect(column("Not met")).toHaveTextContent("At least one critical requirement was not found.");
    for (const [title, count] of [
      ["All critical met", "2"],
      ["Partly met", "0"],
    ] as const) {
      expect(screen.getByRole("heading", { name: title }).parentElement).toHaveTextContent(`${title}${count}`);
    }
  });

  it("puts each candidate in its group, in the order and with the ranks of the server", async () => {
    await openResults({
      results: buildResults({
        evaluated: [
          candidate(3, { score: 80 }),
          candidate(5, { score: 80 }),
          candidate(7, { group: "critical_partly_met", score: 95 }),
          candidate(8, { group: "critical_not_found" }),
        ],
      }),
    });

    expect(names(column("All critical met"))).toEqual(["candidate-3.pdf", "candidate-5.pdf"]);
    expect(names(column("Partly met"))).toEqual(["candidate-7.pdf"]);
    expect(names(column("Not met"))).toEqual(["candidate-8.pdf"]);
    expect(cards().map((card) => card.textContent?.match(/^\d+/)?.[0])).toEqual(["3", "5", "7", "8"]);
  });

  it("shows the score ring and the bars on a card", async () => {
    const ratings = [buildRatingView({ requirement_text: "Python", rating: 1 })];

    await openResults({ results: buildResults({ evaluated: [candidate(1, { score: 83.67, ratings })] }) });

    const [card] = cards() as [HTMLElement];
    expect(within(card).getByText("84")).toBeInTheDocument();
    expect(within(card).getByTitle("Python: Partly met")).toBeInTheDocument();
    expect(within(card).getByText("0 of 1")).toBeInTheDocument();
  });

  it.each([
    [{ unconfirmed_count: 1 }, ["1 quote not confirmed"]],
    [{ unconfirmed_count: 2, shortened: true }, ["2 quotes not confirmed", "Shortened"]],
    [{ shortened: true }, ["Shortened"]],
    [{}, []],
  ])("tags a card of %j with %j", async (overrides, tags) => {
    await openResults({ results: buildResults({ evaluated: [candidate(1, overrides)] }) });

    const [card] = cards() as [HTMLElement];
    const found = within(card).queryAllByText(/not confirmed|^Shortened$/);
    expect(found.map((tag) => tag.textContent)).toEqual(tags);
  });

  it("says that a column is empty", async () => {
    await openResults({ results: buildResults({ evaluated: [candidate(1)] }) });

    expect(column("All critical met")).not.toHaveTextContent("No candidates");
    expect(column("Partly met")).toHaveTextContent("No candidates");
    expect(column("Not met")).toHaveTextContent("No candidates");
  });

  it("says that results are awaited while running", async () => {
    await openResults({
      results: none,
      evaluation: running,
      session: buildSession({ has_vacancy: true, requirement_count: 1, resume_count: 3 }),
    });

    for (const title of GROUP_TITLES) expect(column(title)).toHaveTextContent("Waiting for results");
    expect(screen.queryByText("No candidates")).not.toBeInTheDocument();
  });

  it("shows the progress while running, and no other actions on the resumes", async () => {
    await openResults({
      results: buildResults({ evaluated: [candidate(1)], not_evaluated: [buildPendingCandidate()] }),
      evaluation: running,
    });

    expect(screen.getByText("Evaluating resumes")).toBeInTheDocument();
    expect(screen.getByText("1 of 3 done")).toBeInTheDocument();
    const bar = screen.getByRole("progressbar", { name: "Evaluating resumes" });
    expect(bar).toHaveAttribute("aria-valuenow", "1");
    expect(bar).toHaveAttribute("aria-valuemax", "3");
    expect(screen.queryByText(/not evaluated/)).not.toBeInTheDocument();
    noButton("Re-evaluate all");
    noButton(/^Evaluate|Try again/);
  });

  it("shows the candidates as they finish", async () => {
    useFakeClock();
    const { state, queryClient } = await openResults({
      results: none,
      evaluation: running,
      session: buildSession({ has_vacancy: true, requirement_count: 1, resume_count: 3 }),
    });
    state.results = buildResults({ evaluated: [candidate(1)] });
    state.evaluation = buildEvaluationStatus({ done: 3 });

    await advance(1_000);
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    expect(cards()).toHaveLength(1);
    expect(screen.queryByText("Evaluating resumes")).not.toBeInTheDocument();
    expect(button("Re-evaluate all")).toBeInTheDocument();
  });

  it.each([
    [1, "1 resume not evaluated", "Evaluate 1 resume"],
    [2, "2 resumes not evaluated", "Evaluate 2 resumes"],
  ])("offers to evaluate %s waiting resumes", async (count, title, label) => {
    const not_evaluated = Array.from({ length: count }, (_, index) =>
      buildPendingCandidate({ resume_id: 10 + index, filename: `waiting-${index}.pdf` }),
    );
    const { user, state, calls } = await openResults({ results: buildResults({ not_evaluated }) });

    expect(screen.getByText(title)).toBeInTheDocument();
    expect(button("Re-evaluate all")).toBeInTheDocument();
    expect(screen.queryByText("waiting-0.pdf")).not.toBeInTheDocument();
    await user.click(button(label));

    await waitFor(() => expect(calls).toEqual([["POST evaluation", { restart: false }]]));
    expect(state.evaluation.running).toBe(true);
  });

  it("evaluates everyone again while some resumes wait, after a question", async () => {
    const { user, calls } = await openResults({ results: buildResults({ not_evaluated: [buildPendingCandidate()] }) });

    await user.click(button("Re-evaluate all"));
    const dialog = await screen.findByRole("alertdialog", { name: "Evaluate everyone again?" });
    await user.click(within(dialog).getByRole("button", { name: "Re-evaluate all" }));

    await waitFor(() => expect(calls).toEqual([["POST evaluation", { restart: true }]]));
  });

  it("does not offer to evaluate again when nobody is evaluated", async () => {
    await openResults({ results: buildResults({ evaluated: [], not_evaluated: [buildPendingCandidate()] }) });

    expect(button("Evaluate 1 resume")).toBeInTheDocument();
    noButton("Re-evaluate all");
  });

  it("lists the failed resumes with their errors among the waiting ones", async () => {
    const not_evaluated = [
      buildPendingCandidate(),
      buildPendingCandidate({ resume_id: 3, filename: "broken.pdf", status: "failed", error: "No answer in time." }),
    ];

    await openResults({ results: buildResults({ not_evaluated }) });

    expect(button("Evaluate 2 resumes")).toBeInTheDocument();
    const lines = within(screen.getByRole("list", { name: "Failed resumes" })).getAllByRole("listitem");
    expect(lines).toHaveLength(1);
    expect(lines[0]).toHaveTextContent("broken.pdf");
    expect(lines[0]).toHaveTextContent("No answer in time.");
  });

  it("offers to try again when all of the waiting ones failed", async () => {
    const not_evaluated = [buildPendingCandidate({ status: "failed", error: "No answer in time." })];
    const { user, calls } = await openResults({ results: buildResults({ not_evaluated }) });

    noButton(/^Evaluate/);
    await user.click(button("Try again"));

    await waitFor(() => expect(calls).toEqual([["POST evaluation", { restart: false }]]));
  });

  it("asks before it evaluates everyone again", async () => {
    const { user, calls } = await openResults();

    await user.click(button("Re-evaluate all"));
    const dialog = await screen.findByRole("alertdialog", { name: "Evaluate everyone again?" });
    await user.click(within(dialog).getByRole("button", { name: "Re-evaluate all" }));

    await waitFor(() => expect(calls).toEqual([["POST evaluation", { restart: true }]]));
  });

  it.each([
    ["none is required", noCritical],
    ["the critical one is not included", excludedCritical],
  ])("has one list ranked by score when %s", async (_case, requirements) => {
    await openResults({ requirements, results: buildResults({ evaluated: [candidate(1), candidate(2)] }) });

    expect(
      screen.getByText("There are no critical requirements, so candidates are ranked by score only."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "All critical met" })).not.toBeInTheDocument();
    expect(cards()).toHaveLength(2);
  });

  it("says that the one list is empty", async () => {
    await openResults({
      requirements: noCritical,
      results: buildResults({ evaluated: [], not_evaluated: [buildPendingCandidate()] }),
    });

    expect(screen.getByText("No results yet")).toBeInTheDocument();
  });

  it("says how long the results are kept", async () => {
    await openResults();

    expect(
      screen.getByText("Results are kept for 24 hours after your last activity. Download them to keep a copy."),
    ).toBeInTheDocument();
  });

  it("goes back to the vacancy without any resume", async () => {
    const served = serveResults({ results: none });

    const app = renderApp(`/s/${served.session.session_id}/results`);

    await waitFor(() => expect(app.currentPath()).toBe(`/s/${served.session.session_id}/vacancy`));
  });

  it.each(["results", "requirements", "evaluation"])(
    "offers to try again when the %s cannot be loaded",
    async (part) => {
      const served = serveResults();
      let broken = true;
      // Without an answer the request goes on to the handlers of the session.
      server.use(
        http.get(`${served.base}/${part}`, () => {
          if (!broken) return undefined;
          return HttpResponse.json({ detail: { code: "broken", message: "It broke." } }, { status: 500 });
        }),
      );
      const app = renderApp(`/s/${served.session.session_id}/results`);

      expect(await screen.findByRole("alert")).toHaveTextContent("It broke.");
      broken = false;
      await app.user.click(button("Try again"));

      expect(await screen.findByText("Scores help you compare candidates. The decision is yours.")).toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    },
  );

  it("downloads the results under the name of the vacancy", async () => {
    const files = captureDownloads();
    const served = serveResults({ vacancy: buildVacancyText({ name: "QA lead" }) });
    server.use(http.get(`${served.base}/results.csv`, () => new HttpResponse("Rank")));
    const { user } = await showResults(served.base);

    await user.click(button("Download CSV"));

    await waitFor(() => expect(files).toHaveLength(1));
    expect(files[0]?.name).toMatch(/^QA_lead_results_\d{4}-\d\d-\d\d_\d\d-\d\d\.csv$/);
    expect(await files[0]?.blob.text()).toBe("Rank");
    expect(await screen.findByText(`Downloaded ${files[0]?.name}`)).toBeInTheDocument();
  });

  it("cannot download without an evaluated candidate", async () => {
    await openResults({ results: buildResults({ evaluated: [], not_evaluated: [buildPendingCandidate()] }) });

    expect(button("Download CSV")).toBeDisabled();
  });

  it("says why the download failed", async () => {
    const served = serveResults();
    server.use(http.get(`${served.base}/results.csv`, () => HttpResponse.error()));
    const { user } = await showResults(served.base);

    await user.click(button("Download CSV"));

    expect(await screen.findByText("Cannot reach the server. Check that the backend is running.")).toBeInTheDocument();
  });
});
