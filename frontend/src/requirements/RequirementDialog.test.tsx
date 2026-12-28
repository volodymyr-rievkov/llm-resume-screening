import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { RequirementDialog } from "./RequirementDialog";

const textBox = () => screen.getByRole("textbox", { name: "Requirement text" });

function open(submitLabel = "Add", initial = "") {
  const user = userEvent.setup();
  const onSubmit = vi.fn();
  const onClose = vi.fn();
  render(
    <RequirementDialog
      title="Requirement"
      submitLabel={submitLabel}
      initial={initial}
      maxLength={90}
      onSubmit={onSubmit}
      onClose={onClose}
    />,
  );
  return { user, onSubmit, onClose };
}

describe("Enter in the requirement dialog", () => {
  it.each([
    ["adds", "Add", "", "  Kafka  ", "Kafka"],
    ["saves", "Save", "Python", " 3", "Python 3"],
  ])("%s the text", async (_case, label, initial, typed, sent) => {
    const { user, onSubmit, onClose } = open(label, initial);

    await user.type(textBox(), `${typed}{Enter}`);

    expect(onSubmit).toHaveBeenCalledExactlyOnceWith(sent);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("starts a new line with Shift", async () => {
    const { user, onSubmit, onClose } = open();

    await user.type(textBox(), "Kafka{Shift>}{Enter}{/Shift}Redis");

    expect(textBox()).toHaveValue("Kafka\nRedis");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it.each([
    ["an empty", ""],
    ["a blank", ""],
    ["an unchanged", "Python"],
  ])("only closes for %s text", async (kind, initial) => {
    const { user, onSubmit, onClose } = open("Save", initial);

    await user.type(textBox(), kind === "an empty" ? "{Enter}" : "  {Enter}");

    expect(onClose).toHaveBeenCalledOnce();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it.each([
    ["is held", { repeat: true }, false],
    ["ends a composition", { isComposing: true }, true],
  ])("does not submit when it %s", async (_case, event, passedOn) => {
    const { user, onSubmit, onClose } = open();
    await user.type(textBox(), "Kafka");

    // `false`: the key was stopped, so it adds no line either.
    expect(fireEvent.keyDown(textBox(), { key: "Enter", ...event })).toBe(passedOn);

    expect(onSubmit).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("presses no button while it is held", async () => {
    const { user, onClose } = open();
    screen.getByRole("button", { name: "Cancel" }).focus();

    await user.keyboard("{Enter>3}");

    expect(onClose).toHaveBeenCalledOnce();
  });
});
