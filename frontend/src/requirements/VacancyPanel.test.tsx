import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { writeVacancyDraft } from "@/session/vacancy-draft-storage";
import { buildRequirements, buildVacancyDraft, buildVacancyText } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { placeOf, recordScrolls } from "@/test/quotes";
import { renderApp } from "@/test/render";
import { boardConfig, card, cardButton, openRequirements, requirement } from "@/test/requirements-page";
import { server } from "@/test/server";
import { serveRequirements } from "@/test/session-backend";

const text = "\u{1F600} We need:\n<b>Python</b>,\n5 years.\n\nFluent English.";
const vacancy = buildVacancyText({ name: "QA lead", text });
const python = requirement(1, "critical", "Python skills", {
  quote: "Python</b>, 5 years",
  quote_place: placeOf("Python</b>,\n5 years", text),
});
const english = requirement(2, "critical", "English skills", {
  quote: "Fluent English",
  quote_place: placeOf("Fluent English", text),
});
const invented = requirement(3, "must_have", "Invented", { quote: "Java", quote_confirmed: false });
const requirements = buildRequirements({ items: [python, english, invented] });

const PYTHON_QUOTE = `"${python.quote}"`;
const ENGLISH_QUOTE = `"${english.quote}"`;
const scrolled = recordScrolls();

const panel = () => screen.getByRole("dialog");
const inPanel = () => within(panel());
const noPanel = () => waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
const mark = () => panel().querySelector("mark");
const showVacancy = () => screen.getByRole("button", { name: "Show vacancy" });
const quote = (name = PYTHON_QUOTE) => screen.getByRole("button", { name });

async function openDetails(name = python.text) {
  const app = await openRequirements({ requirements, vacancy });
  await app.user.click(cardButton(name, "Details"));
  return app;
}

/** The page while the vacancy answers as given; it is not waited for. */
async function openWithVacancy(answer: () => Response | Promise<Response>) {
  serveRequirements({ config: boardConfig(), requirements });
  server.use(http.get("/api/sessions/session-1/vacancy", answer));
  const app = renderApp("/s/session-1/requirements");
  await screen.findByRole("article", { name: python.text });
  return app;
}

describe("from a quote to the vacancy", () => {
  it("opens the text with the place marked, in the middle and focused, also after an emoji", async () => {
    const { user } = await openDetails();
    expect(quote()).toHaveAttribute("title", "Show in the vacancy");

    await user.click(quote());

    await waitFor(() => expect(mark()).toHaveFocus());
    expect(mark()?.textContent).toBe("Python</b>,\n5 years");
    expect(scrolled).toEqual([mark()]);
    expect(inPanel().getByTestId("vacancy-text").textContent).toBe(text);
  });

  it("marks the quote of another card after closing", async () => {
    const { user } = await openDetails();
    await user.click(quote());
    await waitFor(() => expect(mark()).toHaveFocus());
    await user.keyboard("{Escape}");
    await noPanel();
    await user.click(cardButton(english.text, "Details"));

    await user.click(quote(ENGLISH_QUOTE));

    await waitFor(() => expect(mark()).toHaveFocus());
    expect(mark()?.textContent).toBe("Fluent English");
    expect(panel().querySelectorAll("mark")).toHaveLength(1);
  });

  it("leaves a quote without a place as plain text", async () => {
    await openDetails(invented.text);

    expect(card(invented.text)).toHaveTextContent('"Java"');
    expect(screen.queryByRole("button", { name: '"Java"' })).not.toBeInTheDocument();
  });

  it("marks the place once a slow text has come", async () => {
    const held = holdAnswer(() => HttpResponse.json(vacancy));
    const { user } = await openWithVacancy(held.answer);
    await user.click(cardButton(python.text, "Details"));

    await user.click(quote());
    expect(panel()).toHaveAccessibleName("Vacancy");
    expect(mark()).toBeNull();
    held.release();

    await waitFor(() => expect(mark()).toHaveFocus());
    expect(scrolled).toEqual([mark()]);
  });

  it.each(["Escape", "Close"])("returns the focus to the quote by %s and leaves the card open", async (way) => {
    const { user, calls } = await openDetails();
    quote().focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(mark()).toHaveFocus());

    if (way === "Escape") await user.keyboard("{Escape}");
    else await user.click(inPanel().getByRole("button", { name: "Close" }));

    await noPanel();
    await waitFor(() => expect(quote()).toHaveFocus());
    expect(cardButton(python.text, "Details")).toHaveAttribute("aria-expanded", "true");
    expect(calls).toEqual([]);
  });
});

describe("Show vacancy", () => {
  it("shows the whole text from its start, as text, under the vacancy name", async () => {
    const { user } = await openRequirements({ requirements, vacancy });

    await user.click(showVacancy());

    expect(panel()).toHaveAccessibleName("QA lead");
    expect(inPanel().getByText("The requirements were extracted from this text.")).toBeInTheDocument();
    const shown = inPanel().getByTestId("vacancy-text");
    expect(shown.textContent).toBe(text);
    expect(shown).toHaveClass("whitespace-pre-wrap");
    expect(shown.children).toHaveLength(0);
    await waitFor(() => expect(inPanel().getByRole("button", { name: "Close" })).toHaveFocus());
  });

  it("has no mark after a quote was shown", async () => {
    const { user } = await openDetails();
    await user.click(quote());
    await waitFor(() => expect(mark()).toHaveFocus());
    await user.keyboard("{Escape}");
    await noPanel();
    scrolled.length = 0;

    await user.click(showVacancy());

    expect(inPanel().getByTestId("vacancy-text").textContent).toBe(text);
    expect(mark()).toBeNull();
    expect(scrolled).toEqual([]);
    await user.keyboard("{Escape}");
    await noPanel();
    await waitFor(() => expect(showVacancy()).toHaveFocus());
  });

  it("is titled Vacancy when the vacancy has no name", async () => {
    const { user } = await openRequirements({ requirements, vacancy: buildVacancyText({ name: "" }) });

    await user.click(showVacancy());

    expect(panel()).toHaveAccessibleName("Vacancy");
  });

  it("shows the stored text while the draft differs", async () => {
    writeVacancyDraft("session-1", buildVacancyDraft({ text: "Another text" }));
    const { user } = await openRequirements({ requirements, vacancy });

    await user.click(showVacancy());

    expect(inPanel().getByTestId("vacancy-text").textContent).toBe(text);
  });

  it("says why the text cannot be loaded and tries again", async () => {
    let broken = true;
    const { user } = await openWithVacancy(() =>
      broken
        ? HttpResponse.json({ detail: { code: "broken", message: "It broke." } }, { status: 500 })
        : HttpResponse.json(vacancy),
    );
    await user.click(showVacancy());
    expect(await inPanel().findByRole("alert")).toHaveTextContent("It broke.");

    broken = false;
    await user.click(inPanel().getByRole("button", { name: "Try again" }));

    expect((await inPanel().findByTestId("vacancy-text")).textContent).toBe(text);
    expect(inPanel().queryByRole("alert")).not.toBeInTheDocument();
  });
});
