import type { KeyboardEvent } from "react";

/** For a dialog: a held Enter must not press what it opened or what comes after it. */
export function ignoreHeldEnter(event: KeyboardEvent) {
  if (event.key === "Enter" && event.repeat) event.preventDefault();
}
