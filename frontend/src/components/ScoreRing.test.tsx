import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ScoreRing } from "./ScoreRing";

const arcs = (container: HTMLElement) => container.querySelectorAll("circle[stroke-dasharray]");

describe("ScoreRing", () => {
  it.each([
    [83.67, "84"],
    [0, "0"],
    [100, "100"],
  ])("shows %s as the whole number %s", (score, text) => {
    render(<ScoreRing score={score} size="small" />);

    expect(screen.getByText(text)).toBeInTheDocument();
  });

  it("hides the drawing from assistive technology", () => {
    const { container } = render(<ScoreRing score={50} size="large" />);

    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("draws no arc at 0", () => {
    const { container } = render(<ScoreRing score={0} size="small" />);

    expect(arcs(container)).toHaveLength(0);
  });

  it.each([
    [50, "50 100"],
    [100, "100 100"],
  ])("fills the ring by %s percent", (score, dash) => {
    const { container } = render(<ScoreRing score={score} size="small" />);

    expect(arcs(container)[0]).toHaveAttribute("stroke-dasharray", dash);
  });

  it("has the same colours for every score", () => {
    const low = render(<ScoreRing score={1} size="small" />).container;
    const high = render(<ScoreRing score={99} size="small" />).container;
    const colours = (container: HTMLElement) =>
      [...container.querySelectorAll("stop, circle")].map((node) => node.getAttribute("class"));

    expect(colours(low)).toEqual(colours(high));
  });

  it("gives each ring its own gradient", () => {
    const { container } = render(
      <>
        <ScoreRing score={1} size="small" />
        <ScoreRing score={2} size="small" />
      </>,
    );
    const [first, second] = [...container.querySelectorAll("linearGradient")].map((node) => node.id);

    expect(first).not.toBe(second);
  });
});
