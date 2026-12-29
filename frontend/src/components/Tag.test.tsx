import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Tag } from "./Tag";

it.each([
  [undefined, "text-muted"],
  ["good", "text-good"],
  ["warn", "text-warn"],
  ["bad", "text-bad"],
  ["accent", "text-accent-dark"],
] as const)("shows its text in the colours of the tone %s", (tone, colour) => {
  render(<Tag tone={tone}>Edited</Tag>);

  expect(screen.getByText("Edited")).toHaveClass(colour);
});
