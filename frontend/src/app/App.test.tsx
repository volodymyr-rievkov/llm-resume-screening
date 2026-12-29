import { screen } from "@testing-library/react";
import { toast } from "sonner";
import { expect, it } from "vitest";
import { renderApp } from "@/test/render";
import { serveSession } from "@/test/session-backend";

it.each(["/nowhere", "/s", "/s/session-1/nowhere"])(
  "leads the unknown address %s to the stored session",
  async (path) => {
    localStorage.setItem("resume-screening.session", "session-1");
    serveSession();

    const { currentPath } = renderApp(path);

    expect(await screen.findByRole("heading", { level: 1, name: "Start with the vacancy" })).toBeInTheDocument();
    expect(currentPath()).toBe("/s/session-1/vacancy");
  },
);

it("shows toasts at the bottom left, away from the side panel", async () => {
  serveSession();
  renderApp("/s/session-1/vacancy");

  toast("Saved");

  const list = (await screen.findByText("Saved")).closest("ol");
  expect(list).toHaveAttribute("data-y-position", "bottom");
  expect(list).toHaveAttribute("data-x-position", "left");
});
