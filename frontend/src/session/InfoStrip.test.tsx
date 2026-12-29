import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { client } from "@/api/client";
import { advance, useFakeClock } from "@/test/clock";
import { captureDownloads } from "@/test/downloads";
import { buildConfig, buildResults, buildSession } from "@/test/factories";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { type SessionBackend, serveSession, sessionGone } from "@/test/session-backend";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const session = () => client.GET("/api/sessions/{session_id}", { params: { path: { session_id: "session-1" } } });

beforeEach(useFakeClock);

async function openSession(backend: SessionBackend = {}) {
  const served = serveSession(backend);
  const app = renderApp("/s/session-1/vacancy");
  await screen.findByRole("heading", { level: 1 });
  return { ...app, ...served };
}

/** The countdown sentence, found by the hint that explains it. */
const countdown = (hours = "24 hours") => screen.getByTitle(`Any action starts the ${hours} again`);
const shows = (text: string) => expect(countdown()).toHaveTextContent(`Session data will be deleted in ${text}`);

describe("InfoStrip", () => {
  it("warns about real data and shows the configured time to live", async () => {
    await openSession({ config: buildConfig({ session_ttl_seconds: 7_200 }) });

    expect(screen.getByText("Use test data only.").parentElement).toHaveTextContent(
      "Use test data only. Personal details are not hidden: resume text goes to the model provider as is.",
    );
    expect(countdown("2 hours")).toHaveTextContent("Session data will be deleted in 2 h 0 min");
  });

  it("counts down from the last answer of the session", async () => {
    await openSession();
    shows("24 h 0 min");

    await advance(MINUTE);
    shows("23 h 59 min");
    expect(screen.queryByRole("button", { name: "Keep it" })).not.toBeInTheDocument();

    await advance(23 * HOUR);
    shows("59 min");

    await advance(58 * MINUTE + 1_000);
    shows("59 s");
  });

  it("starts again after a request of the session, but not after one that finds no session", async () => {
    await openSession();
    await advance(HOUR);

    await session();
    await advance(1_000);

    shows("24 h 0 min");

    server.use(http.get("/api/sessions/session-1/resumes", () => sessionGone()));
    await advance(HOUR);
    await client.GET("/api/sessions/{session_id}/resumes", { params: { path: { session_id: "session-1" } } });
    await advance(1_000);

    shows("23 h 0 min");
  });

  it("warns in the last hour without a request of its own", async () => {
    let requests = 0;
    const count = () => {
      requests += 1;
    };
    server.events.on("request:start", count);
    const { queryClient } = await openSession({ results: buildResults() });
    await vi.waitFor(() => expect(queryClient.isFetching()).toBe(0));
    const loaded = requests;

    await advance(23 * HOUR + MINUTE);

    shows("59 min");
    expect(screen.getByRole("button", { name: "Keep it" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
    expect(requests).toBe(loaded);
    server.events.removeListener("request:start", count);
  });

  it("offers no download without an evaluated candidate", async () => {
    await openSession();

    await advance(23 * HOUR + MINUTE);

    expect(screen.getByRole("button", { name: "Keep it" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download CSV" })).not.toBeInTheDocument();
  });

  it("extends the session on 'Keep it'", async () => {
    const { user } = await openSession();
    await advance(23 * HOUR + MINUTE);

    await user.click(screen.getByRole("button", { name: "Keep it" }));

    expect(await screen.findByText("Session extended")).toBeInTheDocument();
    await advance(1_000);
    shows("24 h 0 min");
  });

  it("says why the session could not be extended", async () => {
    const { user } = await openSession();
    await advance(23 * HOUR + MINUTE);
    server.use(http.get("/api/sessions/session-1", () => HttpResponse.error()));

    await user.click(screen.getByRole("button", { name: "Keep it" }));

    expect(await screen.findByText("Cannot reach the server. Check that the backend is running.")).toBeInTheDocument();
    expect(screen.queryByText("Session extended")).not.toBeInTheDocument();
  });

  it("keeps the time and the warning when the proxy finds no backend", async () => {
    const { user } = await openSession();
    await advance(23 * HOUR + MINUTE);
    server.use(http.get("/api/sessions/session-1", () => new HttpResponse(null, { status: 500 })));

    await user.click(screen.getByRole("button", { name: "Keep it" }));
    await screen.findByText("The server gave an unexpected answer. Check that the backend is running.");
    await advance(1_000);

    shows("59 min");
    expect(screen.getByRole("button", { name: "Keep it" })).toBeInTheDocument();
  });

  it("downloads the results in the last hour", async () => {
    const files = captureDownloads();
    const { user, vacancy } = await openSession({
      session: buildSession({ has_vacancy: true }),
      results: buildResults(),
    });
    server.use(http.get("/api/sessions/session-1/results.csv", () => new HttpResponse("Rank")));
    await advance(23 * HOUR + MINUTE);

    await user.click(await screen.findByRole("button", { name: "Download CSV" }));

    await waitFor(() => expect(files).toHaveLength(1));
    const name = vacancy.name.replace(" ", "_");
    expect(files[0]?.name).toMatch(new RegExp(`^${name}_results_`));
    expect(await screen.findByText(`Downloaded ${files[0]?.name}`)).toBeInTheDocument();
  });

  it("says why the results could not be downloaded", async () => {
    const files = captureDownloads();
    const { user } = await openSession({ results: buildResults() });
    server.use(http.get("/api/sessions/session-1/results.csv", () => HttpResponse.error()));
    await advance(23 * HOUR + MINUTE);

    await user.click(await screen.findByRole("button", { name: "Download CSV" }));

    expect(await screen.findByText("Cannot reach the server. Check that the backend is running.")).toBeInTheDocument();
    expect(files).toEqual([]);
  });
});
