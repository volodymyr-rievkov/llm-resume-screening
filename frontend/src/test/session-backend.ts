import { HttpResponse, http } from "msw";
import type * as Api from "@/api/types";
import {
  buildConfig,
  buildEvaluationStatus,
  buildRequirements,
  buildResults,
  buildSession,
  buildVacancyText,
} from "./factories";
import { server } from "./server";

export interface SessionBackend {
  session?: Api.Session;
  config?: Api.Config;
  results?: Api.Results;
  evaluation?: Api.EvaluationStatus;
  vacancy?: Api.VacancyText;
}

/** The error answer of a session the server no longer has. */
export const sessionGone = () =>
  HttpResponse.json({ detail: { code: "session_not_found", message: "Session not found." } }, { status: 404 });

/** Answers every request the session pages make on their own. */
export function serveSession({
  session = buildSession(),
  config = buildConfig({ session_ttl_seconds: 86_400 }),
  results = buildResults({ evaluated: [] }),
  evaluation = buildEvaluationStatus(),
  vacancy = buildVacancyText(),
}: SessionBackend = {}) {
  const base = `/api/sessions/${session.session_id}`;
  server.use(
    http.get("/api/config", () => HttpResponse.json(config)),
    http.get(base, () => HttpResponse.json(session)),
    http.get(`${base}/results`, () => HttpResponse.json(results)),
    http.get(`${base}/evaluation`, () => HttpResponse.json(evaluation)),
    http.get(`${base}/vacancy`, () => HttpResponse.json(vacancy)),
  );
  return { session, config, results, evaluation, vacancy };
}

export interface ExtractionBackend extends SessionBackend {
  requirements?: Api.Requirements;
  /** The answer of the extraction instead of the requirements. */
  extract?: () => Response | Promise<Response>;
}

/**
 * A session whose vacancy can be saved and extracted: `state` follows the requests and can be changed by a test.
 * `calls` holds the method, the path inside the session and the body of every change.
 */
export function serveExtraction({ requirements = buildRequirements(), extract, ...backend }: ExtractionBackend = {}) {
  const served = serveSession(backend);
  const state = { session: served.session, vacancy: served.vacancy };
  const calls: [string, unknown][] = [];
  const base = `/api/sessions/${state.session.session_id}`;
  server.use(
    http.get(base, () => HttpResponse.json(state.session)),
    http.get(`${base}/vacancy`, () => HttpResponse.json(state.vacancy)),
    http.put(`${base}/vacancy`, async ({ request }) => {
      const body = (await request.json()) as Api.VacancyText;
      calls.push(["PUT vacancy", body]);
      const changed = !state.session.has_vacancy || body.text !== state.vacancy.text;
      state.vacancy = { name: body.name, text: body.text };
      const requirement_count = changed ? 0 : state.session.requirement_count;
      state.session = { ...state.session, has_vacancy: true, requirement_count };
      return HttpResponse.json({ name: body.name, char_count: body.text.length, changed });
    }),
    http.patch(`${base}/vacancy`, async ({ request }) => {
      const body = (await request.json()) as Api.VacancyName;
      calls.push(["PATCH vacancy", body]);
      state.vacancy = { ...state.vacancy, name: body.name.trim() };
      return HttpResponse.json({ name: state.vacancy.name });
    }),
    http.post(`${base}/requirements/extract`, async ({ request }) => {
      calls.push(["POST requirements/extract", await request.json()]);
      if (extract) return extract();
      state.session = { ...state.session, requirement_count: requirements.items.length };
      return HttpResponse.json(requirements);
    }),
  );
  return { ...served, requirements, state, calls };
}
