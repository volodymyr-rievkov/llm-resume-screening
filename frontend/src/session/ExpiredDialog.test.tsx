import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { client } from "@/api/client";
import { advance, useFakeClock } from "@/test/clock";
import { buildConfig, buildSession, buildSessionCreated } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { serveSession, sessionGone } from "@/test/session-backend";
import { readStoredSession } from "./stored-session";

const DAY = 86_400_000;
const dialog = () => screen.findByRole("alertdialog", { name: "The session has expired" });
const goneDialog = () => screen.findByRole("alertdialog", { name: "The session no longer exists" });
const GONE_BODY = "It has expired or was deleted. You can start with a new vacancy.";
const serveGone = () => server.use(http.get("/api/sessions/session-1", () => sessionGone()));
/** Lets the time run out for a session that the server has deleted. */
const expire = async () => {
  serveGone();
  await advance(DAY);
};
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
    serveGone();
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
    await expire();
    await dialog();
    serveSession();

    await client.GET("/api/sessions/{session_id}", { params: { path: { session_id: "session-1" } } });
    await advance(1_000);

    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  it("opens for a query that finds no session", async () => {
    serveSession();
    serveGone();

    renderApp("/s/session-1/vacancy");

    expect(await goneDialog()).toHaveAccessibleDescription(GONE_BODY);
    expect(screen.queryByText("Session not found.")).not.toBeInTheDocument();
    expect(readStoredSession()).toBeNull();
  });

  it("opens for a change that finds no session", async () => {
    await openSession();

    await goneRequest();

    expect(await goneDialog()).toHaveAccessibleDescription(GONE_BODY);
  });

  it("names the configured time", async () => {
    useFakeClock();
    serveSession({ config: buildConfig({ session_ttl_seconds: 7_200 }) });
    renderApp("/s/session-1/vacancy");
    await screen.findByRole("heading", { level: 1 });
    serveGone();

    await advance(7_200_000);

    expect(await dialog()).toHaveAccessibleDescription(/after 2 hours without activity/);
  });

  it("keeps its text when the time runs out while it is open", async () => {
    useFakeClock();
    await openSession();
    await goneRequest();
    await goneDialog();

    await expire();
    await goneRequest();

    expect(await goneDialog()).toBeInTheDocument();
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
    await expire();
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
    await goneDialog();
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
    await goneDialog();
    server.use(http.post("/api/sessions", () => HttpResponse.error()));

    await user.click(startButton());

    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(currentPath()).toBe("/");
    expect(readStoredSession()).toBeNull();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });
});

describe("a time that is up", () => {
  const asked = () => {
    const requests = { count: 0 };
    const answer = { now: () => HttpResponse.error() as Response | Promise<Response> };
    server.use(
      http.get("/api/sessions/session-1", () => {
        requests.count += 1;
        return answer.now();
      }),
    );
    return { requests, answer };
  };
  const noDialog = () => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

  it("starts again when the server still has the session", async () => {
    useFakeClock();
    const { queryClient } = await openSession();
    const { requests, answer } = asked();
    answer.now = () => HttpResponse.json(buildSession());

    await advance(DAY);
    await waitFor(() => expect(requests.count).toBe(1));
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));
    await advance(1_000);

    noDialog();
    expect(screen.getByTitle(/^Any action starts/)).toHaveTextContent("24 h 0 min");
  });

  it("is asked about again after a while when there is no answer", async () => {
    useFakeClock();
    const { queryClient } = await openSession();
    const { requests, answer } = asked();
    await advance(DAY);
    await waitFor(() => expect(requests.count).toBe(1));
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    for (let second = 0; second < 9; second += 1) await advance(1_000);
    expect(requests.count).toBe(1);
    noDialog();
    answer.now = () => sessionGone();
    await advance(1_000);

    expect(await dialog()).toBeInTheDocument();
    expect(requests.count).toBe(2);
    await advance(20_000);
    expect(requests.count).toBe(2);
  });

  it("is asked about once at a time", async () => {
    useFakeClock();
    await openSession();
    const { requests, answer } = asked();
    const held = holdAnswer(() => sessionGone());
    answer.now = held.answer;

    await advance(DAY);
    await waitFor(() => expect(requests.count).toBe(1));
    await advance(20_000);
    expect(requests.count).toBe(1);
    held.release();

    expect(await dialog()).toBeInTheDocument();
  });
});
