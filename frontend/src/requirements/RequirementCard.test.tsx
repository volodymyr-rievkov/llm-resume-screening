import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildRequirement } from "@/test/factories";
import { RequirementCard } from "./RequirementCard";

describe("RequirementCard", () => {
  it("is plain under the pointer: nothing of it takes a drag", () => {
    const card = buildRequirement();
    const actions = {
      open: false,
      only: false,
      onToggle: vi.fn(),
      onEdit: vi.fn(),
      onDelete: vi.fn(),
      onShowQuote: vi.fn(),
    };

    render(<RequirementCard card={card} actions={actions} />);

    const text = screen.getByText(card.text);
    expect(screen.getByRole("article", { name: card.text })).not.toHaveClass("cursor-grab");
    expect(text).not.toHaveAttribute("tabindex");
    expect(text).not.toHaveClass("touch-none");
  });
});
