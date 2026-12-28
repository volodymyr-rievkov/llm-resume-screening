import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { client } from "@/api/client";
import { advance, useFakeClock } from "@/test/clock";
import { buildConfig, buildSession, buildSessionCreated } from "@/test/factories";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { serveSession, sessionGone } from "@/test/session-backend";
import { readStoredSession } from "./stored-session";

const DAY = 86_400_000;
const dialog = () => screen.findByRole("alertdialog", { name: "The session has expired" });
const startButton = () => screen.getByRole("button", { name: "Start a new session" });
const goneRequest = () => {
  server.use(http.post("/api/sessions/session-1/requirements/extract", () => sessionGone()));
  return client.POST("/api/sessions/{session_id}/requirements/extract", {
    params: { path: { session_id: "session-1" } },
  });
};

async function openSession() {
  serveSession();
  const app = renderApp("/s/session-1/vacancy");
  await screen.findByRole("heading", { level: 1 });
  return app;
}

function serveNewSession() {
  serveSession({ session: buildSession({ session_id: "session-2" }) });
  server.use(
    http.post("/api/sessions", () =>
      HttpResponse.json(buildSessionCreated({ session_id: "session-2" }), { status: 201 }),
    ),
  );
}

describe("ExpiredDialog", () => {
  it("opens when the time is up, with the configured time, and cannot be closed", async () => {
    useFakeClock();
    const { user } = await openSession();
    await advance(DAY - 2_000);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

    await advance(3_000);

    expect(await dialog()).toHaveAccessibleDescription(
      "Its data was deleted after 24 hours without activity. You can start with a new vacancy.",
    );
    await user.keyboard("{Escape}");
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toEqual([startButton()]);
  });

  it("stays open when a late answer arrives", async () => {
    useFakeClock();
    await openSession();
    await advance(DAY);
    await dialog();

    await client.GET("/api/sessions/{session_id}", { params: { path: { session_id: "session-1" } } });
    await advance(1_000);

    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  it("opens for a query that finds no session", async () => {
    serveSession({ config: buildConfig({ session_ttl_seconds: 7_200 }) });
    server.use(http.get("/api/sessions/session-1", () => sessionGone()));

    renderApp("/s/session-1/vacancy");

    expect(await dialog()).toHaveAccessibleDescription(/after 2 hours without activity/);
    expect(screen.queryByText("Session not found.")).not.toBeInTheDocument();
    expect(readStoredSession()).toBeNull();
  });

  it("opens for a change that finds no session", async () => {
    await openSession();

    await goneRequest();

    expect(await dialog()).toBeInTheDocument();
  });

  it("ignores the missing session of another page", async () => {
    await openSession();
    server.use(http.get("/api/sessions/session-0", () => sessionGone()));

    await client.GET("/api/sessions/{session_id}", { params: { path: { session_id: "session-0" } } });

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("starts a new session with its own time to live", async () => {
    useFakeClock();
    const { user, currentPath, queryClient } = await openSession();
    await advance(DAY);
    await dialog();
    serveNewSession();

    await user.click(startButton());

    await waitFor(() => expect(currentPath()).toBe("/s/session-2/vacancy"));
    await screen.findByRole("heading", { level: 1 });
    await advance(1_000);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(readStoredSession()).toBe("session-2");
    expect(queryClient.getQueryCache().findAll({ queryKey: ["session", "session-1"] })).toEqual([]);
  });

  it("asks only once for the new session", async () => {
    const { user } = await openSession();
    await goneRequest();
    await dialog();
    let release = () => {};
    let created = 0;
    server.use(
      http.post("/api/sessions", async () => {
        created += 1;
        await new Promise<void>((resolve) => {
          release = resolve;
        });
        return HttpResponse.error();
      }),
    );

    await user.click(startButton());
    await waitFor(() => expect(startButton()).toBeDisabled());
    await user.click(startButton());

    expect(created).toBe(1);
    release();
  });

  it("leaves it to the start page when the new session cannot be created", async () => {
    const { user, currentPath } = await openSession();
    await goneRequest();
    await dialog();
    server.use(http.post("/api/sessions", () => HttpResponse.error()));

    await user.click(startButton());

    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(currentPath()).toBe("/");
    expect(readStoredSession()).toBeNull();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });
});
