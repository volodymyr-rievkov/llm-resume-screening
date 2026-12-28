import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { renderApp } from "@/test/render";

it("shows the placeholder page", () => {
  renderApp("/");

  expect(screen.getByRole("heading", { level: 1, name: "Resume screening" })).toBeInTheDocument();
});
