import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Notice } from "./Notice";

it("is a warning by default, with its action beside the text", () => {
  render(<Notice action={<button type="button">Fix it</button>}>Something is off.</Notice>);

  expect(screen.getByRole("status")).toHaveTextContent("Something is off.Fix it");
  expect(screen.getByRole("status")).toHaveClass("text-warn");
});

it("is an alert when it reports an error", () => {
  render(<Notice tone="bad">It failed.</Notice>);

  expect(screen.getByRole("alert")).toHaveClass("text-bad");
});
