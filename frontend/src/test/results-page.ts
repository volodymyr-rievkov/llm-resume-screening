import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { expect } from "vitest";
import type * as Api from "@/api/types";
import { buildRequirements, buildResults, buildSession } from "./factories";
import { renderApp } from "./render";
import { server } from "./server";
import { type ResumesBackend, serveResumes } from "./session-backend";

export interface ResultsBackend extends ResumesBackend {
  requirements?: Api.Requirements;
}

/** A session on its results. `state.results` is what the server answers next; a test may change it. */
export function serveResults({ requirements = buildRequirements(), ...backend }: ResultsBackend = {}) {
  const results = backend.results ?? buildResults();
  const session =
    backend.session ??
    buildSession({
      has_vacancy: true,
      requirement_count: requirements.items.length,
      resume_count: results.evaluated.length + results.not_evaluated.length,
    });
  const served = serveResumes({ ...backend, session, results });
  const state = Object.assign(served.state, { results, requirements });
  const base = `/api/sessions/${session.session_id}`;
  server.use(
    http.get(`${base}/results`, () => {
      state.reads.results += 1;
      return HttpResponse.json(state.results);
    }),
    http.get(`${base}/requirements`, () => HttpResponse.json(state.requirements)),
  );
  return { ...served, state, base };
}

/** Renders the results step of an already served session and waits until it is loaded. */
export async function showResults(base: string) {
  const app = renderApp(`${base.replace("/api/sessions", "/s")}/results`);
  await screen.findByText("Scores help you compare candidates. The decision is yours.");
  await waitFor(() => expect(app.queryClient.isFetching()).toBe(0));
  return app;
}

export async function openResults(backend: ResultsBackend = {}) {
  const served = serveResults(backend);
  return { ...(await showResults(served.base)), ...served };
}
