import { HttpResponse, http } from "msw";
import type * as Api from "@/api/types";
import { buildConfig, buildEvaluationStatus, buildResults, buildSession, buildVacancyText } from "./factories";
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
