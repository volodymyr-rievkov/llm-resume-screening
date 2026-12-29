import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { buildSession, buildSessionCreated, buildVacancyDraft } from "@/test/factories";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { serveSession, sessionGone } from "@/test/session-backend";
import { readStoredSession, storeSession } from "./stored-session";
import { readVacancyDraft, writeVacancyDraft } from "./vacancy-draft-storage";

/** Answers `POST /sessions` with the new session and counts the calls. */
function serveNewSession() {
  const created = { count: 0 };
  serveSession({ session: buildSession({ session_id: "session-2" }) });
  server.use(
    http.post("/api/sessions", () => {
      created.count += 1;
      return HttpResponse.json(buildSessionCreated({ session_id: "session-2" }), { status: 201 });
    }),
  );
  return created;
}

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

describe("HomePage", () => {
  it("creates a session when none is stored", async () => {
    const created = serveNewSession();

    const { currentPath } = renderApp("/");

    await heading("Start with the vacancy");
    expect(currentPath()).toBe("/s/session-2/vacancy");
    expect(readStoredSession()).toBe("session-2");
    expect(created.count).toBe(1);
  });

  it.each([
    ["/", "/s/session-2/vacancy"],
    ["/s/session-2/vacancy", "/s/session-2/vacancy"],
  ])("opens %s also when the browser blocks its storage", async (path, opened) => {
    const blocked = vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    try {
      serveNewSession();

      const { currentPath } = renderApp(path);

      await heading("Start with the vacancy");
      expect(currentPath()).toBe(opened);
    } finally {
      blocked.mockRestore();
    }
  });

  it("creates only one session under StrictMode", async () => {
    const created = serveNewSession();

    renderApp("/", { strict: true });

    await heading("Start with the vacancy");
    expect(created.count).toBe(1);
  });

  it("reuses the stored session", async () => {
    storeSession("session-1");
    serveSession();

    const { currentPath } = renderApp("/");

    await heading("Start with the vacancy");
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });

  it("removes the vacancy draft of a session the server no longer has", async () => {
    storeSession("session-1");
    writeVacancyDraft("session-1", buildVacancyDraft());
    serveNewSession();
    server.use(http.get("/api/sessions/session-1", () => sessionGone()));

    renderApp("/");

    await heading("Start with the vacancy");
    expect(readVacancyDraft("session-1")).toBeNull();
  });

  it("replaces a stored session the server no longer has", async () => {
    storeSession("session-1");
    const created = serveNewSession();
    server.use(http.get("/api/sessions/session-1", () => sessionGone()));

    const { currentPath } = renderApp("/");

    await heading("Start with the vacancy");
    expect(currentPath()).toBe("/s/session-2/vacancy");
    expect(readStoredSession()).toBe("session-2");
    expect(created.count).toBe(1);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("opens the requirements of a session that has them", async () => {
    storeSession("session-1");
    serveSession({ session: buildSession({ requirement_count: 2 }) });

    const { currentPath } = renderApp("/");

    await heading("Review the requirements");
    expect(currentPath()).toBe("/s/session-1/requirements");
  });

  it("offers to try again when the server cannot be reached, and keeps the stored session", async () => {
    storeSession("session-1");
    server.use(http.get("/api/sessions/session-1", () => HttpResponse.error()));
    const { user, currentPath } = renderApp("/");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cannot reach the server. Check that the backend is running.",
    );
    expect(readStoredSession()).toBe("session-1");

    serveSession();
    await user.click(screen.getByRole("button", { name: "Try again" }));

    await heading("Start with the vacancy");
    expect(currentPath()).toBe("/s/session-1/vacancy");
  });
});
