import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect } from "vitest";

/** The focus moves into a dialog a moment after it opens. */
export const focusInDialog = (name?: string | RegExp) =>
  waitFor(() =>
    expect(screen.getByRole("alertdialog", { name })).toContainElement(document.activeElement as HTMLElement),
  );

/** Enter held on the focused element. Like a keyboard, it repeats only after a dialog has the focus. */
export async function holdEnter() {
  let pressed = false;
  const beforeEachPress = async () => {
    // Also called before the first press, when there is no dialog yet.
    if (pressed) await focusInDialog();
    pressed = true;
  };
  await userEvent.setup({ advanceTimers: beforeEachPress }).keyboard("{Enter>4}");
}
