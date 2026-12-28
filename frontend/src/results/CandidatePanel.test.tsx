import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { queryKeys } from "@/api/queries";
import type { Candidate, Resume } from "@/api/types";
import { advance, useFakeClock } from "@/test/clock";
import {
  buildCandidate,
  buildEvaluationStatus,
  buildPendingCandidate,
  buildQuoteLocation,
  buildRatingView,
  buildResults,
  buildResume,
  buildResumeText,
  buildSession,
} from "@/test/factories";
import { openResults } from "@/test/results-page";
import { openResumes, resumesConfig } from "@/test/resumes-page";
import { server } from "@/test/server";
import { sessionGone } from "@/test/session-backend";

const jane = buildCandidate({
  score: 83.666,
  rank: 2,
  ratings: [
    buildRatingView({ requirement_id: 1, requirement_text: "Python", rating: 2, explanation: "Five years." }),
    buildRatingView({
      requirement_id: 2,
      requirement_text: "English",
      rating: 1,
      explanation: "Level unclear.",
      quote: "Speaks English",
      evidence_confirmed: false,
    }),
    buildRatingView({
      requirement_id: 3,
      category: "nice_to_have",
      requirement_text: "Kubernetes",
      rating: 0,
      explanation: "Not mentioned.",
      quote: null,
    }),
  ],
});
const john = buildCandidate({
  resume_id: 2,
  filename: "john-roe.pdf",
  rank: 3,
  group: "critical_not_found",
  score: 10,
  ratings: [buildRatingView({ requirement_text: "Python", rating: 0, quote: null })],
});

const storedResume = (candidate: Candidate, overrides: Partial<Resume> = {}) =>
  buildResume({ id: candidate.resume_id, filename: candidate.filename, status: "done", ...overrides });

const text = "Jane Doe\n<b>Python</b> & <script>alert(1)</script>\n\nEnglish";

/** Answers the texts of the resumes; `asked` lists the ids in the order of the requests. */
function serveTexts(answer: (id: number) => Response = () => HttpResponse.json(buildResumeText({ text }))) {
  const asked: number[] = [];
  server.use(
    http.get("/api/sessions/session-1/resumes/:id/text", ({ params }) => {
      asked.push(Number(params.id));
      return answer(Number(params.id));
    }),
  );
  return asked;
}

const panel = () => screen.getByRole("dialog");
const inPanel = () => within(panel());
const noPanel = () => waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
const tab = (name: string) => inPanel().getByRole("tab", { name });
const card = (name = "jane-doe.pdf") => screen.getByRole("button", { name: new RegExp(name) });
const resumeName = (name = "jane-doe.pdf") => screen.getByRole("button", { name });
const rating = (name: string) => inPanel().getByRole("listitem", { name });
const shownText = () => inPanel().getByTestId("resume-text");

async function openFromCard(results = buildResults({ evaluated: [jane, john] })) {
  const asked = serveTexts();
  const app = await openResults({ results });
  await app.user.click(card());
  return { ...app, asked };
}

const scrolled: Element[] = [];
beforeEach(() => {
  scrolled.length = 0;
  Element.prototype.scrollIntoView = function (this: Element) {
    scrolled.push(this);
  };
});

describe("candidate panel from the results", () => {
  it("opens on the evaluation with the score, rank and group", async () => {
    const { asked } = await openFromCard();

    expect(panel()).toHaveAccessibleName("jane-doe.pdf");
    expect(inPanel().getByText("Score 83.67, rank 2, all critical met")).toBeInTheDocument();
    expect(inPanel().getByText("84")).toBeInTheDocument();
    expect(tab("Evaluation")).toHaveAttribute("aria-selected", "true");
    expect(tab("Resume text")).toHaveAttribute("aria-selected", "false");
    expect(asked).toEqual([]);
  });

  it("has each requirement with its rating, explanation and quote, under its category", async () => {
    await openFromCard();

    expect(
      inPanel()
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual(["Critical", "Nice to have"]);
    expect(rating("Python")).toHaveTextContent('PythonMetFive years."Python, 5 years"');
    expect(rating("English")).toHaveTextContent('EnglishPartly metLevel unclear."Speaks English"');
    expect(rating("Kubernetes")).toHaveTextContent("KubernetesNot foundNot mentioned.");
    expect(rating("Kubernetes").querySelector("blockquote")).toBeNull();
    expect(inPanel().getByText("Evaluated by test-model")).toBeInTheDocument();
  });

  it("flags only the quote that was not found", async () => {
    await openFromCard();

    const flag = "This quote was not found in the resume";
    expect(within(rating("English")).getByText(flag)).toBeInTheDocument();
    expect(inPanel().getAllByText(flag)).toHaveLength(1);
  });

  it("scrolls to the requirement of a clicked segment and highlights it", async () => {
    const { user } = await openFromCard();

    await user.click(inPanel().getByRole("button", { name: "English: Partly met" }));

    expect(scrolled).toEqual([rating("English")]);
    expect(rating("English")).toHaveAttribute("aria-current", "true");

    await user.click(inPanel().getByRole("button", { name: "Python: Met" }));

    expect(rating("Python")).toHaveAttribute("aria-current", "true");
    expect(rating("English")).not.toHaveAttribute("aria-current");
  });

  it("shows the text with its line breaks and as text", async () => {
    const { user } = await openFromCard();

    await user.click(tab("Resume text"));

    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();
    expect(shownText().textContent).toBe(text);
    expect(shownText()).toHaveClass("whitespace-pre-wrap");
    expect(shownText().children).toHaveLength(0);
    expect(inPanel().getByText("This exact text is sent to the model.")).toBeInTheDocument();
  });

  it("says that a shortened resume was cut, with the configured limit", async () => {
    const asked = serveTexts();
    const { user } = await openResults({
      config: { ...resumesConfig(), max_text_chars: 12_345 },
      results: buildResults({ evaluated: [{ ...jane, shortened: true }] }),
    });

    await user.click(card());
    await user.click(tab("Resume text"));

    expect(
      await inPanel().findByText(
        "This exact text is sent to the model. The file was longer, so only the first 12,345 characters are used.",
      ),
    ).toBeInTheDocument();
    expect(asked).toEqual([1]);
  });

  it("asks for the text once for two openings", async () => {
    const { user, asked } = await openFromCard();
    await user.click(tab("Resume text"));
    await inPanel().findByTestId("resume-text");
    await user.click(inPanel().getByRole("button", { name: "Close" }));
    await noPanel();

    await user.click(card());
    await user.click(tab("Resume text"));

    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();
    expect(asked).toEqual([1]);
  });

  it("says why the text cannot be loaded and tries again", async () => {
    let broken = true;
    const { user } = await openFromCard();
    serveTexts(() =>
      broken
        ? HttpResponse.json({ detail: { code: "broken", message: "It broke." } }, { status: 500 })
        : HttpResponse.json(buildResumeText({ text: "Back again" })),
    );

    await user.click(tab("Resume text"));
    expect(await inPanel().findByRole("alert")).toHaveTextContent("It broke.");
    broken = false;
    await user.click(inPanel().getByRole("button", { name: "Try again" }));

    expect(await inPanel().findByText("Back again")).toBeInTheDocument();
    expect(inPanel().queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows another candidate from the start after it is switched", async () => {
    const { user, asked } = await openFromCard();
    await user.click(tab("Resume text"));
    await inPanel().findByTestId("resume-text");
    await user.keyboard("{Escape}");
    await noPanel();

    await user.click(card("john-roe.pdf"));

    expect(panel()).toHaveAccessibleName("john-roe.pdf");
    expect(inPanel().getByText("Score 10.00, rank 3, not met")).toBeInTheDocument();
    expect(tab("Evaluation")).toHaveAttribute("aria-selected", "true");
    expect(rating("Python")).not.toHaveAttribute("aria-current");
    await user.click(tab("Resume text"));
    await waitFor(() => expect(asked).toEqual([1, 2]));
  });

  it.each(["button", "Escape"])("closes by %s and returns the focus to the card", async (way) => {
    const { user } = await openResults();
    card().focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(panel()).toContainElement(document.activeElement as HTMLElement));

    if (way === "Escape") await user.keyboard("{Escape}");
    else await user.click(inPanel().getByRole("button", { name: "Close" }));

    await noPanel();
    await waitFor(() => expect(card()).toHaveFocus());
  });

  it("goes through the close button, the tabs and the segments with the keyboard", async () => {
    const { user } = await openFromCard();
    const close = inPanel().getByRole("button", { name: "Close" });
    await waitFor(() => expect(close).toHaveFocus());

    await user.tab();
    expect(tab("Evaluation")).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(tab("Resume text")).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(tab("Resume text")).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowLeft}{Enter}");
    await user.tab();
    expect(inPanel().getByRole("tabpanel")).toHaveFocus();
    await user.tab();
    expect(inPanel().getByRole("button", { name: "Python: Met" })).toHaveFocus();
  });

  it("falls back to the text when the result is deleted, and offers it again when it is back", async () => {
    serveTexts();
    useFakeClock();
    const running = buildEvaluationStatus({ running: true, processing: 1, done: 1 });
    const { user, state, queryClient } = await openResults({
      results: buildResults({ evaluated: [jane], not_evaluated: [buildPendingCandidate()] }),
      evaluation: running,
    });
    const tick = async () => {
      await advance(1_000);
      await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    };
    await user.click(card());

    state.results = buildResults({ evaluated: [], not_evaluated: [buildPendingCandidate({ resume_id: 1 })] });
    state.evaluation = buildEvaluationStatus({ running: true, processing: 2 });
    await tick();

    expect(inPanel().queryByRole("tab", { name: "Evaluation" })).not.toBeInTheDocument();
    expect(tab("Resume text")).toHaveAttribute("aria-selected", "true");
    expect(inPanel().queryByText(/^Score /)).not.toBeInTheDocument();
    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();

    state.results = buildResults({ evaluated: [jane] });
    state.evaluation = buildEvaluationStatus({ done: 2 });
    await tick();

    expect(tab("Evaluation")).toBeInTheDocument();
  });

  it("closes when its resume disappears", async () => {
    serveTexts();
    useFakeClock();
    const { user, state } = await openResults({
      results: buildResults({ evaluated: [jane] }),
      evaluation: buildEvaluationStatus({ running: true, processing: 1, done: 1 }),
    });
    await user.click(card());
    expect(panel()).toBeInTheDocument();

    state.results = buildResults({ evaluated: [] });
    state.evaluation = buildEvaluationStatus({ done: 1 });
    await advance(1_000);

    await noPanel();
  });

  it("leaves the expired dialog usable", async () => {
    const { user } = await openFromCard();
    server.use(http.get("/api/sessions/session-1/resumes/:id/text", sessionGone));

    await user.click(tab("Resume text"));

    const dialog = await screen.findByRole("alertdialog");
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));
  });
});

const quoted = "\u{1F600}\u{1F680} Jane Doe\nPython,\n5 years. Speaks English.";

/** Offsets in code points, as the server counts them. */
function locate(requirementId: number, quote: string, source = quoted) {
  const start = Array.from(source.slice(0, source.indexOf(quote))).length;
  return buildQuoteLocation({ requirement_id: requirementId, start, end: start + Array.from(quote).length });
}

const python = locate(1, "Python,\n5 years");
const english = locate(2, "Speaks English");

function serveQuotes(answer: (id: number) => Response | Promise<Response> = () => HttpResponse.json([python])) {
  const asked: number[] = [];
  server.use(
    http.get("/api/sessions/session-1/resumes/:id/quotes", ({ params }) => {
      asked.push(Number(params.id));
      return answer(Number(params.id));
    }),
  );
  return asked;
}

const quoteButton = (name = '"Python, 5 years"') => inPanel().getByRole("button", { name });
const findQuoteButton = (name = '"Python, 5 years"') => inPanel().findByRole("button", { name });
const mark = () => panel().querySelector("mark");

describe("from a quote to the resume", () => {
  const both = buildCandidate({
    ratings: [
      buildRatingView({ requirement_id: 1, requirement_text: "Python", quote: "Python, 5 years" }),
      buildRatingView({ requirement_id: 2, requirement_text: "English", quote: "Speaks English" }),
    ],
  });

  async function openQuotes(candidate = both, places = [python, english]) {
    const texts = serveTexts(() => HttpResponse.json(buildResumeText({ text: quoted })));
    const app = await openResults({ results: buildResults({ evaluated: [candidate] }) });
    const asked = serveQuotes(() => HttpResponse.json(places));
    await app.user.click(card());
    return { ...app, asked, texts };
  }

  it("asks for the places when the panel opens, but not for the text", async () => {
    const { asked, texts } = await openQuotes();

    expect(await findQuoteButton()).toHaveAttribute("title", "Show in the resume");
    expect(asked).toEqual([1]);
    expect(texts).toEqual([]);
  });

  it("opens the text with the place marked, in the middle and focused, also after an emoji", async () => {
    const { user } = await openQuotes();

    await user.click(await findQuoteButton());

    expect(tab("Resume text")).toHaveAttribute("aria-selected", "true");
    await waitFor(() => expect(mark()).toHaveFocus());
    expect(mark()?.textContent).toBe("Python,\n5 years");
    expect(mark()).toHaveClass("bg-accent-soft");
    expect(shownText().textContent).toBe(quoted);
    expect(scrolled).toEqual([mark()]);
  });

  it("marks one quote at a time", async () => {
    const { user } = await openQuotes();
    await user.click(await findQuoteButton());
    await user.click(tab("Evaluation"));

    await user.click(quoteButton('"Speaks English"'));

    await waitFor(() => expect(mark()?.textContent).toBe("Speaks English"));
    expect(panel().querySelectorAll("mark")).toHaveLength(1);
    expect(shownText().textContent).toBe(quoted);
  });

  it("scrolls to the same quote again", async () => {
    const { user } = await openQuotes();
    await user.click(await findQuoteButton());
    await waitFor(() => expect(mark()).toHaveFocus());
    await user.click(tab("Evaluation"));
    scrolled.length = 0;

    await user.click(quoteButton());

    await waitFor(() => expect(mark()).toHaveFocus());
    expect(scrolled).toEqual([mark()]);
  });

  it("has the evaluation out of the way when it moves to a place, also with the text at hand", async () => {
    const { user } = await openQuotes();
    await findQuoteButton();
    const evaluation = inPanel().getByRole("tabpanel");
    const gone: boolean[] = [];
    // Both panels share the height of the sheet, so a shown evaluation would put the place off the middle.
    Element.prototype.scrollIntoView = () => {
      gone.push(evaluation.hidden || evaluation.classList.contains("hidden"));
    };

    for (const quote of ['"Python, 5 years"', '"Speaks English"', '"Speaks English"']) {
      await user.click(quoteButton(quote));
      await waitFor(() => expect(mark()).toHaveFocus());
      await user.click(tab("Evaluation"));
    }

    expect(gone).toEqual([true, true, true]);
    expect(evaluation).toBeVisible();
    expect(evaluation).not.toHaveClass("hidden");
  });

  it("keeps the mark, without moving to it, when the text is opened by its tab", async () => {
    const { user } = await openQuotes();
    await user.click(await findQuoteButton());
    await waitFor(() => expect(mark()).toHaveFocus());
    await user.click(tab("Evaluation"));
    scrolled.length = 0;

    await user.click(tab("Resume text"));

    expect(mark()?.textContent).toBe("Python,\n5 years");
    expect(tab("Resume text")).toHaveFocus();
    expect(scrolled).toEqual([]);
  });

  it("keeps the evaluation as it was for the way back", async () => {
    const { user } = await openQuotes();
    await findQuoteButton();
    await user.click(inPanel().getByRole("button", { name: "English: Met" }));
    const evaluation = inPanel().getByRole("tabpanel");

    await user.click(quoteButton());
    await user.click(tab("Evaluation"));

    // The same element, so the browser keeps its scroll position.
    expect(inPanel().getByRole("tabpanel")).toBe(evaluation);
    expect(rating("English")).toHaveAttribute("aria-current", "true");
  });

  it("goes to the place with the keyboard", async () => {
    const { user } = await openQuotes();
    const quote = await findQuoteButton();
    for (let presses = 0; presses < 10 && document.activeElement !== quote; presses++) await user.tab();
    expect(quote).toHaveFocus();

    await user.keyboard("{Enter}");

    await waitFor(() => expect(mark()).toHaveFocus());
    expect(mark()?.textContent).toBe("Python,\n5 years");
  });

  it("leaves a quote without a place as plain text", async () => {
    await openQuotes(both, [python]);

    await findQuoteButton();

    expect(inPanel().queryByRole("button", { name: '"Speaks English"' })).not.toBeInTheDocument();
    expect(rating("English").querySelector("blockquote")).toHaveTextContent('"Speaks English"');
  });

  it("marks and scrolls once a slow text has come", async () => {
    let answer = () => {};
    const gate = new Promise<void>((resolve) => {
      answer = resolve;
    });
    const { user } = await openQuotes();
    server.use(
      http.get("/api/sessions/session-1/resumes/:id/text", async () => {
        await gate;
        return HttpResponse.json(buildResumeText({ text: quoted }));
      }),
    );

    await user.click(await findQuoteButton());
    expect(mark()).toBeNull();
    expect(scrolled).toEqual([]);
    answer();

    await waitFor(() => expect(mark()).toHaveFocus());
    expect(scrolled).toEqual([mark()]);
  });

  it("does not move to the place after the reader has changed tabs", async () => {
    let answer = () => {};
    const gate = new Promise<void>((resolve) => {
      answer = resolve;
    });
    const { user, queryClient } = await openQuotes();
    server.use(
      http.get("/api/sessions/session-1/resumes/:id/text", async () => {
        await gate;
        return HttpResponse.json(buildResumeText({ text: quoted }));
      }),
    );
    await user.click(await findQuoteButton());
    await user.click(tab("Evaluation"));

    answer();
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    await user.click(tab("Resume text"));

    expect(mark()).not.toBeNull();
    expect(scrolled).toEqual([]);
  });

  it.each([
    ["are still loading", () => new Promise<Response>(() => {})],
    [
      "cannot be loaded",
      () => HttpResponse.json({ detail: { code: "broken", message: "It broke." } }, { status: 500 }),
    ],
  ])("has plain quotes and the rest of the panel while the places %s", async (_state, answer) => {
    serveTexts();
    const { user } = await openResults({ results: buildResults({ evaluated: [both] }) });
    const asked = serveQuotes(answer);

    await user.click(card());
    await waitFor(() => expect(asked).toEqual([1]));

    expect(rating("Python")).toHaveTextContent('"Python, 5 years"');
    expect(inPanel().queryByRole("button", { name: '"Python, 5 years"' })).not.toBeInTheDocument();
    expect(screen.queryByText("It broke.")).not.toBeInTheDocument();
    await user.click(tab("Resume text"));
    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();
  });

  it("does not ask for the places of a resume without a result", async () => {
    serveTexts();
    const { user } = await openResumes({ resumes: [buildResume({ id: 7, filename: "new.pdf" })] });
    const asked = serveQuotes();

    await user.click(resumeName("new.pdf"));
    await inPanel().findByTestId("resume-text");

    expect(asked).toEqual([]);
  });

  it("gets the places again after a resume is evaluated", async () => {
    let places = [english];
    serveTexts();
    useFakeClock();
    const { user, state, queryClient } = await openResults({
      results: buildResults({ evaluated: [both] }),
      evaluation: buildEvaluationStatus({ running: true, processing: 1, done: 1 }),
    });
    serveQuotes(() => HttpResponse.json(places));
    await user.click(card());
    await findQuoteButton('"Speaks English"');

    places = [python];
    state.evaluation = buildEvaluationStatus({ done: 2 });
    await advance(1_000);
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    expect(await findQuoteButton()).toBeInTheDocument();
    expect(inPanel().queryByRole("button", { name: '"Speaks English"' })).not.toBeInTheDocument();
  });
});

describe("candidate panel from the resumes", () => {
  const pending = buildResume({ id: 7, filename: "new.pdf" });

  async function openRows(resumes = [storedResume(jane), pending], results = buildResults({ evaluated: [jane] })) {
    const asked = serveTexts();
    const app = await openResumes({ resumes, results });
    return { ...app, asked };
  }

  it("opens on the text, with the evaluation beside it", async () => {
    const { user, asked } = await openRows();

    await user.click(resumeName());

    expect(tab("Resume text")).toHaveAttribute("aria-selected", "true");
    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();
    expect(await inPanel().findByRole("tab", { name: "Evaluation" })).toBeInTheDocument();
    expect(inPanel().getByText("Score 83.67, rank 2, all critical met")).toBeInTheDocument();
    expect(asked).toEqual([1]);
    await user.click(tab("Evaluation"));
    expect(rating("Python")).toBeInTheDocument();
  });

  it("says that the results did not load, beside the text, and gets the evaluation on a retry", async () => {
    let fails = true;
    const { user, queryClient } = await openRows();
    server.use(
      http.get("/api/sessions/session-1/results", () =>
        fails
          ? HttpResponse.json({ detail: { code: "broken", message: "The results are broken." } }, { status: 500 })
          : HttpResponse.json(buildResults({ evaluated: [jane] })),
      ),
    );
    // As if they had never loaded.
    await queryClient.resetQueries({ queryKey: queryKeys.results("session-1") });
    await user.click(resumeName());

    expect(await inPanel().findByText("The results are broken.")).toBeInTheDocument();
    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();
    expect(inPanel().getAllByRole("tab")).toHaveLength(1);

    fails = false;
    await user.click(inPanel().getByRole("button", { name: "Try again" }));

    expect(await inPanel().findByRole("tab", { name: "Evaluation" })).toBeInTheDocument();
    expect(tab("Resume text")).toHaveAttribute("aria-selected", "true");
    expect(inPanel().queryByText("The results are broken.")).not.toBeInTheDocument();
  });

  it("has only the text for a resume without a result", async () => {
    const { user } = await openRows();

    await user.click(resumeName("new.pdf"));

    expect(await inPanel().findByTestId("resume-text")).toBeInTheDocument();
    expect(inPanel().getAllByRole("tab")).toHaveLength(1);
    expect(inPanel().queryByText(/^Score /)).not.toBeInTheDocument();
  });

  it("closes with Escape and returns the focus to the name", async () => {
    const { user } = await openRows();
    resumeName().focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(panel()).toContainElement(document.activeElement as HTMLElement));

    await user.keyboard("{Escape}");

    await noPanel();
    await waitFor(() => expect(resumeName()).toHaveFocus());
  });

  it("gets the evaluation of its resume while it runs, and stays on the text", async () => {
    serveTexts();
    useFakeClock();
    const { user, state, results } = await openResumes({
      resumes: [buildResume({ status: "processing" })],
      evaluation: buildEvaluationStatus({ running: true, processing: 1 }),
      results: buildResults({ evaluated: [] }),
      session: buildSession({ has_vacancy: true, requirement_count: 1, resume_count: 1 }),
    });
    await user.click(resumeName());

    results.evaluated = [jane];
    state.evaluation = buildEvaluationStatus({ done: 1 });
    state.resumes = [buildResume({ status: "done" })];
    await advance(1_000);

    expect(await inPanel().findByRole("tab", { name: "Evaluation" })).toBeInTheDocument();
    expect(tab("Resume text")).toHaveAttribute("aria-selected", "true");
  });

  it("closes when its resume is removed", async () => {
    serveTexts();
    useFakeClock();
    const { user, state } = await openResumes({
      resumes: [buildResume()],
      evaluation: buildEvaluationStatus({ running: true, processing: 1 }),
    });
    await user.click(resumeName());
    expect(panel()).toBeInTheDocument();

    state.resumes = [];
    state.evaluation = buildEvaluationStatus();
    await advance(1_000);

    await noPanel();
  });
});
