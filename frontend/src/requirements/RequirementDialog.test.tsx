import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { RequirementDialog } from "./RequirementDialog";
import type { ChangeResult } from "./useRequirementChange";

const textBox = () => screen.getByRole("textbox", { name: "Requirement text" });

function open(submitLabel = "Add", initial = "") {
  const user = userEvent.setup();
  const onSubmit = vi.fn<(text: string) => Promise<ChangeResult>>(async () => "applied");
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
    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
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

describe("a change being stored", () => {
  /** Submits "Kafka"; `answer` ends the change. */
  async function submitted() {
    const app = open();
    let answer = (_result: ChangeResult) => {};
    app.onSubmit.mockImplementation(
      () =>
        new Promise((resolve) => {
          answer = resolve;
        }),
    );
    await app.user.type(textBox(), "Kafka");
    await app.user.click(screen.getByRole("button", { name: "Add" }));
    return { ...app, answer: (result: ChangeResult) => answer(result) };
  }

  it("locks the dialog until it is stored", async () => {
    const { user, onSubmit, onClose, answer } = await submitted();

    expect(textBox()).toHaveAttribute("readonly");
    expect(textBox()).toHaveFocus();
    for (const name of ["Add", "Cancel"]) expect(screen.getByRole("button", { name })).toBeDisabled();
    expect(document.querySelector(".animate-spin")).not.toBeNull();
    await user.keyboard("{Enter}{Escape}");
    await user.click(document.body);
    expect(onSubmit).toHaveBeenCalledOnce();
    expect(onClose).not.toHaveBeenCalled();
    answer("applied");

    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
  });

  it("stays with the text when it is declined, and can be sent again", async () => {
    const { user, onSubmit, onClose, answer } = await submitted();

    answer("declined");

    await waitFor(() => expect(textBox()).not.toHaveAttribute("readonly"));
    expect(textBox()).toHaveValue("Kafka");
    expect(onClose).not.toHaveBeenCalled();
    await user.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(2);
  });

  it("says why it failed until the next edit", async () => {
    const { user, onClose, answer } = await submitted();

    answer(new ApiError("requirements_changed", "The requirements have changed.", 409));

    expect(await screen.findByRole("alert")).toHaveTextContent("The requirements have changed.");
    expect(textBox()).toHaveValue("Kafka");
    expect(textBox()).toHaveAccessibleDescription("The requirements have changed.");
    await user.type(textBox(), "!");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("leaves a session that is gone to its own dialog", async () => {
    const { answer } = await submitted();

    answer(new ApiError("session_not_found", "Session not found.", 404));

    await waitFor(() => expect(textBox()).not.toHaveAttribute("readonly"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("a text over the limit", () => {
  it("is counted and cannot be sent until it is shorter", async () => {
    // Emoji: counted as the server counts them.
    const { user, onSubmit } = open("Save", `  ${"😀".repeat(92)} `);

    expect(screen.getByText("2 characters over the limit")).toHaveClass("text-bad");
    expect(screen.queryByText("Up to 90 characters")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.type(textBox(), "{Enter}");
    expect(onSubmit).not.toHaveBeenCalled();

    fireEvent.change(textBox(), { target: { value: "a".repeat(90) } });

    expect(screen.getByText("Up to 90 characters")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onSubmit).toHaveBeenCalledExactlyOnceWith("a".repeat(90));
  });
});
