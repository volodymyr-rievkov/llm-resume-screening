import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { RatingView } from "@/api/types";
import { CATEGORIES } from "@/requirements/board";
import { buildRatingView } from "@/test/factories";
import { RatingBars } from "./RatingBars";

const rated = (requirement_id: number, rating: number, category: RatingView["category"] = "critical") =>
  buildRatingView({ requirement_id, rating, category, requirement_text: `Skill ${requirement_id}` });

const titles = (container: HTMLElement) =>
  [...container.querySelectorAll("[title]")].map((node) => node.getAttribute("title"));

function show(ratings: RatingView[]) {
  return render(<RatingBars ratings={ratings} categories={CATEGORIES} size="small" />);
}

describe("RatingBars", () => {
  it("sorts the segments Met, Partly met, Not found and names each", () => {
    const { container } = show([rated(1, 0), rated(2, 2), rated(3, 1), rated(4, 2)]);

    expect(titles(container)).toEqual(["Skill 2: Met", "Skill 4: Met", "Skill 3: Partly met", "Skill 1: Not found"]);
  });

  it("counts the met ones of a category", () => {
    show([rated(1, 2), rated(2, 1), rated(3, 0)]);

    expect(screen.getByText("1 of 3")).toBeInTheDocument();
  });

  it("has a row per category, in the order of the categories", () => {
    const { container } = show([rated(1, 2, "nice_to_have"), rated(2, 0), rated(3, 2, "must_have")]);

    expect(container).toHaveTextContent("Critical0 of 1Must have1 of 1Nice to have1 of 1");
  });

  it("leaves out a category without ratings", () => {
    show([rated(1, 2, "must_have")]);

    expect(screen.getByText("Must have")).toBeInTheDocument();
    expect(screen.queryByText("Critical")).not.toBeInTheDocument();
    expect(screen.queryByText("Nice to have")).not.toBeInTheDocument();
  });

  it("is empty without ratings", () => {
    const { container } = show([]);

    expect(container).toHaveTextContent("");
  });

  it("has no buttons and no legend when small", () => {
    show([rated(1, 2)]);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText("Partly met")).not.toBeInTheDocument();
  });

  it("has a button per segment when large, which names its requirement", async () => {
    const onSelect = vi.fn();
    render(
      <RatingBars ratings={[rated(1, 0), rated(2, 2)]} categories={CATEGORIES} size="large" onSelect={onSelect} />,
    );

    await userEvent.click(screen.getByRole("button", { name: "Skill 1: Not found" }));

    expect(onSelect).toHaveBeenCalledExactlyOnceWith(1);
    expect(screen.getByRole("button", { name: "Skill 2: Met" })).toHaveAttribute("title", "Skill 2: Met");
  });

  it("explains the segments in a legend when large", () => {
    render(<RatingBars ratings={[rated(1, 2)]} categories={CATEGORIES} size="large" onSelect={vi.fn()} />);

    const legend = screen.getByRole("list", { name: "Legend" });
    expect(legend).toHaveTextContent("MetPartly metNot found");
  });
});
