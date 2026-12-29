import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { writeVacancyDraft } from "@/session/vacancy-draft-storage";
import { buildRequirements, buildVacancyDraft, buildVacancyText } from "@/test/factories";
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

const EDITED = "The vacancy text was edited after these requirements were extracted.";
const NOTHING_CRITICAL =
  "Nothing is critical yet, so candidates will be ranked by score only. Drag a requirement to Critical if candidates cannot do without it.";
const NOT_IN_VACANCY = "This quote is not in the vacancy text. Check the requirement.";

const details = (text: string) => cardButton(text, "Details");
const value = (text: string, term: string) =>
  within(card(text).parentElement as HTMLElement).getByText(term, { selector: "dt" }).nextElementSibling;

describe("RequirementsPage", () => {
  it("shows the three columns with their counts and the weights of the config", async () => {
    await openRequirements();

    expect(screen.getByRole("heading", { level: 1, name: "Review the requirements" })).toBeInTheDocument();
    expect(
      screen.getByText(
        "Drag cards between columns or across the line. Only cards above the line are evaluated; their order does not change the score.",
      ),
    ).toBeInTheDocument();
    expect(column("Critical")).toHaveTextContent("2 of 2");
    expect(column("Critical")).toHaveTextContent("Decides the candidate's group and makes up 60% of the score.");
    expect(column("Must have")).toHaveTextContent("0 of 2");
    expect(column("Must have")).toHaveTextContent("Expected skills, 30% of the score.");
    expect(column("Nice to have")).toHaveTextContent("1 of 1");
    expect(column("Nice to have")).toHaveTextContent("A bonus, 10% of the score.");
    expect(cardTexts("Critical")).toEqual([python.text, sql.text]);
    expect(cardTexts("Nice to have")).toEqual([docker.text, cloud.text]);
    expect(screen.queryByText("Quote not found")).not.toBeInTheDocument();
    expect(screen.queryByText("Too long")).not.toBeInTheDocument();
    expect(screen.queryByText(NOTHING_CRITICAL)).not.toBeInTheDocument();
    expect(screen.queryByText(EDITED)).not.toBeInTheDocument();
  });

  it("draws the line after the limit and dims the cards below it", async () => {
    await openRequirements();

    const line = within(column("Nice to have")).getByText("Not evaluated");
    expect(line.previousElementSibling).toContainElement(card(docker.text));
    expect(line.nextElementSibling).toContainElement(card(cloud.text));
    expect(card(cloud.text)).toHaveClass("border-dashed");
    expect(card(docker.text)).not.toHaveClass("border-dashed");
    expect(within(column("Critical")).queryByText("Not evaluated")).not.toBeInTheDocument();
  });

  it("opens the resumes step", async () => {
    const { user, currentPath, session } = await openRequirements();

    await user.click(screen.getByRole("button", { name: "To resumes" }));

    expect(currentPath()).toBe(`/s/${session.session_id}/resumes`);
  });

  it("tags a quote that was not found and a text that is too long", async () => {
    const missing = requirement(1, "critical", "Invented", { quote_confirmed: false, text_too_long: true });
    const edited = requirement(2, "critical", "Edited", { quote_confirmed: false, source: "manual" });
    await openRequirements({ requirements: buildRequirements({ items: [missing, edited] }) });

    expect(card(missing.text)).toHaveTextContent("Quote not found");
    expect(card(missing.text)).toHaveTextContent("Too long");
    expect(card(edited.text)).not.toHaveTextContent("Quote not found");
  });

  it("opens the details of one card at a time", async () => {
    const { user } = await openRequirements();
    expect(details(python.text)).toHaveAttribute("aria-expanded", "false");

    await user.click(details(python.text));

    expect(details(python.text)).toHaveAttribute("aria-expanded", "true");
    expect(value(python.text, "Source")).toHaveTextContent("LLM");
    expect(value(python.text, "Quote from the vacancy")).toHaveTextContent(`"${python.quote}"`);
    expect(value(python.text, "Status")).toHaveTextContent("Included in the evaluation");
    expect(screen.queryByText(NOT_IN_VACANCY)).not.toBeInTheDocument();

    await user.click(details(cloud.text));

    expect(details(python.text)).toHaveAttribute("aria-expanded", "false");
    expect(value(cloud.text, "Status")).toHaveTextContent("Not included, below the line");
    expect(screen.getAllByText("Source")).toHaveLength(1);

    await user.click(details(cloud.text));

    expect(screen.queryByText("Source")).not.toBeInTheDocument();
  });

  it("says in the details that a quote is not in the vacancy", async () => {
    const missing = requirement(1, "critical", "Invented", { quote_confirmed: false });
    const { user } = await openRequirements({ requirements: buildRequirements({ items: [missing] }) });

    await user.click(details(missing.text));

    expect(screen.getByText(NOT_IN_VACANCY)).toBeInTheDocument();
  });

  it("has no quote in the details of a manual requirement", async () => {
    const manual = requirement(1, "critical", "Added", { quote: null, quote_confirmed: null, source: "manual" });
    const { user } = await openRequirements({ requirements: buildRequirements({ items: [manual] }) });

    await user.click(details(manual.text));

    expect(value(manual.text, "Source")).toHaveTextContent("Manual");
    expect(screen.queryByText("Quote from the vacancy")).not.toBeInTheDocument();
    expect(screen.queryByText(NOT_IN_VACANCY)).not.toBeInTheDocument();
  });

  it("says that nothing is critical", async () => {
    await openRequirements({ requirements: buildRequirements({ items: [docker] }) });

    expect(screen.getByText(NOTHING_CRITICAL).closest('[role="status"]')).toBeInTheDocument();
  });

  it("says that the vacancy text was edited and opens the vacancy", async () => {
    const vacancy = buildVacancyText();
    writeVacancyDraft("session-1", buildVacancyDraft({ text: `${vacancy.text} More.` }));
    const { user, currentPath } = await openRequirements({ vacancy });

    expect((await screen.findByText(EDITED)).closest('[role="status"]')).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open vacancy" }));

    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it("does not mention a draft with the stored text", async () => {
    const vacancy = buildVacancyText();
    writeVacancyDraft("session-1", buildVacancyDraft({ text: vacancy.text, name: "Renamed" }));
    await openRequirements({ vacancy });

    expect(screen.queryByText(EDITED)).not.toBeInTheDocument();
  });

  it("offers to load the requirements again when they cannot be read", async () => {
    serveRequirements({ config: boardConfig(), requirements: buildRequirements({ items: [python] }) });
    server.use(http.get("/api/sessions/session-1/requirements", () => HttpResponse.error(), { once: true }));
    const { user } = renderApp("/s/session-1/requirements");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cannot reach the server. Check that the backend is running.",
    );
    await user.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => expect(cardTexts("Critical")).toEqual([python.text]));
  });
});
