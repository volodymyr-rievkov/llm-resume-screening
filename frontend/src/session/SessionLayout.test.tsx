import { createEvent, fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { buildConfig, buildSession } from "@/test/factories";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { serveSession } from "@/test/session-backend";
import page from "../../index.html?raw";
import icon from "../../public/favicon.svg?raw";
import { readStoredSession } from "./stored-session";

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });
const steps = () => within(screen.getByRole("navigation", { name: "Steps" }));

it("has an icon of its own", () => {
  expect(page).toContain('<link rel="icon" type="image/svg+xml" href="/favicon.svg" />');
  expect(icon).toContain("<svg");
});

describe("SessionLayout", () => {
  it("has the name of the application as the page title", () => {
    expect(page).toContain("<title>LLM-Assisted Resume Screening</title>");
  });

  it("shows a spinner, then the header and the step, and stores the id", async () => {
    serveSession();

    renderApp("/s/session-1/vacancy");

    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    await heading("Start with the vacancy");
    expect(screen.queryByRole("status", { name: "Loading" })).not.toBeInTheDocument();
    expect(screen.getByRole("banner")).toHaveTextContent("LLM-Assisted Resume Screening");
    expect(screen.getByRole("button", { name: "New screening" })).toBeEnabled();
    expect(readStoredSession()).toBe("session-1");
  });

  it("does not let the browser open a file dropped beside a drop area", async () => {
    serveSession();
    renderApp("/s/session-1/vacancy");
    const target = await screen.findByRole("heading", { level: 1 });
    const event = createEvent.drop(target, { dataTransfer: { files: [new File([""], "a.txt")], types: ["Files"] } });

    fireEvent(target, event);

    expect(event.defaultPrevented).toBe(true);
  });

  it("opens the vacancy step by default", async () => {
    serveSession();

    const { currentPath } = renderApp("/s/session-1");

    await heading("Start with the vacancy");
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it("links the reachable steps and marks the current one", async () => {
    serveSession({ session: buildSession({ requirement_count: 2 }) });
    const { user, currentPath } = renderApp("/s/session-1/requirements");
    await heading("Review the requirements");

    expect(steps().getByRole("link", { name: /Requirements/ })).toHaveAttribute("aria-current", "step");
    expect(steps().getByRole("link", { name: /Vacancy/ })).not.toHaveAttribute("aria-current");
    expect(steps().getByRole("button", { name: /Results/ })).toBeDisabled();

    await user.click(steps().getByRole("link", { name: /Resumes/ }));

    await heading("Add resumes");
    expect(currentPath()).toBe("/s/session-1/resumes");
    expect(steps().getByRole("link", { name: /Resumes/ })).toHaveAttribute("aria-current", "step");
  });

  it("opens every step at its top, and leaves the position alone while it is open", async () => {
    serveSession({ session: buildSession({ requirement_count: 2 }) });
    const { user, queryClient } = renderApp("/s/session-1/requirements");
    await heading("Review the requirements");
    const scrollTo = vi.spyOn(window, "scrollTo");

    await user.click(steps().getByRole("link", { name: /Resumes/ }));
    await heading("Add resumes");

    expect(scrollTo.mock.calls).toEqual([[0, 0]]);

    await queryClient.refetchQueries();

    expect(scrollTo).toHaveBeenCalledTimes(1);
  });

  it("opens the results of a session with resumes", async () => {
    serveSession({ session: buildSession({ requirement_count: 2, resume_count: 1 }) });
    const { user } = renderApp("/s/session-1/vacancy");
    await heading("Start with the vacancy");

    await user.click(steps().getByRole("link", { name: /Results/ }));

    await heading("Results");
  });

  it.each([
    ["requirements", buildSession()],
    ["resumes", buildSession()],
    ["results", buildSession({ requirement_count: 2 })],
    ["results", buildSession({ requirement_count: 2, resume_count: 1, extracting: true })],
  ])("redirects the unreachable step %s to the vacancy", async (step, session) => {
    serveSession({ session });

    const { currentPath } = renderApp(`/s/session-1/${step}`);

    await heading("Start with the vacancy");
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it.each([
    ["the config", "/api/config", buildConfig()],
    ["the session", "/api/sessions/session-1", buildSession()],
  ])("offers to try again when %s cannot be loaded", async (_name, path, body) => {
    serveSession();
    server.use(http.get(path, () => new HttpResponse("Bad gateway", { status: 502 })));
    const { user } = renderApp("/s/session-1/vacancy");

    expect(await screen.findByRole("alert")).toHaveTextContent("The server gave an unexpected answer.");
    expect(readStoredSession()).toBe(path === "/api/config" ? "session-1" : null);

    server.use(http.get(path, () => HttpResponse.json(body)));
    await user.click(screen.getByRole("button", { name: "Try again" }));

    await heading("Start with the vacancy");
  });
});
