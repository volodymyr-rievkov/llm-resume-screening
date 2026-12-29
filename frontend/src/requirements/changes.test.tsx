import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { focusInDialog, holdEnter } from "@/test/dialogs";
import { buildRequirements } from "@/test/factories";
import {
  card,
  cardButton,
  cardTexts,
  cloud,
  column,
  docker,
  fourCards,
  openRequirements,
  python,
  requirement,
  sql,
} from "@/test/requirements-page";

const TOOLTIP = "At least one requirement is needed";

const addButton = (name: string) => within(column(name)).getByRole("button", { name: "+ Add requirement" });
const textBox = () => screen.getByRole("textbox", { name: "Requirement text" });
const dialog = (name: string) => screen.getByRole("dialog", { name });
const noDialog = () => expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

describe("adding a requirement", () => {
  it.each([
    ["Critical", "critical", "Requirement added", true],
    ["Nice to have", "nice_to_have", "Added below the line. Drag it up to include it.", false],
  ] as const)("adds to %s and says where it went", async (name, category, message, included) => {
    const { user, state, calls } = await openRequirements({
      requirements: buildRequirements({ items: [python, docker] }),
    });
    const added = requirement(9, category, "Kafka", { included, source: "manual" });
    state.answer = buildRequirements({ items: [python, docker, added] });

    await user.click(addButton(name));
    expect(dialog(`Add to ${name}`)).toHaveTextContent("Up to 90 characters");
    expect(textBox()).toHaveAttribute("maxlength", "90");
    expect(textBox()).toHaveValue("");
    await user.type(textBox(), "  Kafka  ");
    await user.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(calls).toEqual([["POST requirements", { category, text: added.text }]]);
    expect(cardTexts(name)).toContain(added.text);
    await waitFor(noDialog);
  });

  it.each([
    ["nothing", ""],
    ["only whitespace", "   "],
  ])("sends nothing for %s", async (_case, text) => {
    const { user, calls } = await openRequirements();

    await user.click(addButton("Critical"));
    if (text) await user.type(textBox(), text);
    await user.click(screen.getByRole("button", { name: "Add" }));

    noDialog();
    expect(calls).toEqual([]);
  });

  it.each(["Cancel", "{Escape}"])("sends nothing after %s", async (way) => {
    const { user, calls } = await openRequirements();

    await user.click(addButton("Critical"));
    await user.type(textBox(), "Kafka");
    if (way === "Cancel") await user.click(screen.getByRole("button", { name: way }));
    else await user.keyboard(way);

    await waitFor(noDialog);
    expect(calls).toEqual([]);
  });
});

describe("editing a requirement", () => {
  it("saves the new text", async () => {
    const { user, state, calls } = await openRequirements();
    const changed = { ...python, text: "Python 3", source: "manual" as const };
    state.answer = buildRequirements({ items: [changed, sql, docker, cloud] });

    await user.click(cardButton(python.text, "Edit"));
    expect(dialog("Edit requirement")).toHaveTextContent(
      "The source will change to Manual. The original quote stays in the details.",
    );
    expect(textBox()).toHaveValue(python.text);
    await user.type(textBox(), " 3");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(cardTexts("Critical")).toEqual([changed.text, sql.text]));
    expect(calls).toEqual([[`PATCH requirements/${python.id}`, { text: changed.text }]]);
    await waitFor(noDialog);
  });

  it.each([
    ["unchanged", `  ${python.text} `],
    ["empty", " "],
  ])("sends nothing for an %s text", async (_case, text) => {
    const { user, calls } = await openRequirements();

    await user.click(cardButton(python.text, "Edit"));
    await user.clear(textBox());
    await user.type(textBox(), text);
    await user.click(screen.getByRole("button", { name: "Save" }));

    noDialog();
    expect(calls).toEqual([]);
  });
});

describe("deleting a requirement", () => {
  it("deletes it on Enter", async () => {
    const { user, state, calls } = await openRequirements();
    state.answer = buildRequirements({ items: [python, docker, cloud] });

    await user.click(cardButton(sql.text, "Delete"));
    await focusInDialog();
    await user.keyboard("{Enter}");

    expect(await screen.findByText("Requirement deleted")).toBeInTheDocument();
    expect(calls).toEqual([[`DELETE requirements/${sql.id}`, null]]);
  });

  it.each([
    ["the next card", python, [sql, docker, cloud], () => cardButton(sql.text, "Details")],
    ["the card before the last one", sql, [python, docker, cloud], () => cardButton(python.text, "Details")],
  ])("moves the focus to %s", async (_case, deleted, left, next) => {
    const { user, state } = await openRequirements();
    state.answer = buildRequirements({ items: left });

    await user.click(cardButton(deleted.text, "Delete"));
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(next()).toHaveFocus());
    expect(cardTexts("Critical")).not.toContain(deleted.text);
  });

  it("moves the focus to the add button of an emptied column", async () => {
    const { user, state } = await openRequirements({ requirements: buildRequirements({ items: [python, docker] }) });
    state.answer = buildRequirements({ items: [docker] });

    await user.click(cardButton(python.text, "Delete"));
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(addButton("Critical")).toHaveFocus());
  });

  it("is only asked about when Enter is held on the card", async () => {
    const { calls } = await openRequirements();
    cardButton(sql.text, "Delete").focus();

    await holdEnter();

    expect(screen.getByRole("alertdialog", { name: "Delete this requirement?" })).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("asks with the text and deletes it", async () => {
    const { user, state, calls } = await openRequirements();
    state.answer = buildRequirements({ items: [python, docker, cloud] });

    await user.click(cardButton(sql.text, "Delete"));
    const question = screen.getByRole("alertdialog", { name: "Delete this requirement?" });
    expect(question).toHaveAccessibleDescription(sql.text);
    await user.click(within(question).getByRole("button", { name: "Delete" }));

    expect(await screen.findByText("Requirement deleted")).toBeInTheDocument();
    expect(calls).toEqual([[`DELETE requirements/${sql.id}`, null]]);
    expect(cardTexts("Critical")).toEqual([python.text]);
  });

  it("keeps it when the user declines", async () => {
    const { user, calls } = await openRequirements();

    await user.click(cardButton(sql.text, "Delete"));
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(calls).toEqual([]);
    expect(card(sql.text)).toBeInTheDocument();
  });

  it("is not possible for the only requirement, and says why", async () => {
    const { user, calls } = await openRequirements({ requirements: buildRequirements({ items: [python] }) });
    const button = cardButton(python.text, "Delete");

    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveAccessibleDescription(TOOLTIP);
    expect(screen.getByRole("tooltip")).toHaveTextContent(TOOLTIP);
    button.focus();
    expect(button).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.click(button);

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("has no explanation while there are others", async () => {
    await openRequirements({ requirements: fourCards() });

    expect(cardButton(python.text, "Delete")).not.toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });
});
