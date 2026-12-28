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

export interface RequirementsBackend extends SessionBackend {
  requirements?: Api.Requirements;
}

/** The list as the server stores a new order. */
function reorder({ items }: Api.Requirements, order: Api.RequirementsOrder, config: Api.Config): Api.Requirements {
  return {
    items: (Object.keys(order) as Api.Category[]).flatMap((category) =>
      order[category].map((id, index) => ({
        ...(items.find((item) => item.id === id) as Api.Requirement),
        category,
        included: index < (config.categories[category] as Api.CategoryConfig).limit,
      })),
    ),
  };
}

/**
 * A session with requirements. A test sets `state.answer` to what the list becomes with the next changes and
 * `state.failure` to refuse them; `calls` holds the method, the path inside the session and the body of every change.
 */
export function serveRequirements({ requirements = buildRequirements(), ...backend }: RequirementsBackend = {}) {
  const session = backend.session ?? buildSession({ has_vacancy: true, requirement_count: requirements.items.length });
  const served = serveSession({ ...backend, session });
  const state: {
    requirements: Api.Requirements;
    session: Api.Session;
    evaluation: Api.EvaluationStatus;
    answer?: Api.Requirements;
    failure?: () => Response | Promise<Response>;
    reads: number;
  } = { requirements, session, evaluation: served.evaluation, reads: 0 };
  const calls: [string, unknown][] = [];
  const base = `/api/sessions/${session.session_id}`;
  const change = async (name: string, body: unknown) => {
    calls.push([name, body]);
    if (state.failure) return state.failure();
    state.requirements = state.answer ?? state.requirements;
    state.session = { ...state.session, requirement_count: state.requirements.items.length };
    return HttpResponse.json(state.requirements);
  };
  server.use(
    http.get(base, () => HttpResponse.json(state.session)),
    http.get(`${base}/evaluation`, () => HttpResponse.json(state.evaluation)),
    http.get(`${base}/requirements`, () => {
      state.reads += 1;
      return HttpResponse.json(state.requirements);
    }),
    http.post(`${base}/requirements`, async ({ request }) => change("POST requirements", await request.json())),
    http.put(`${base}/requirements/order`, async ({ request }) => {
      const body = (await request.json()) as Api.RequirementsOrder;
      if (!state.failure) state.requirements = reorder(state.requirements, body, served.config);
      return change("PUT requirements/order", body);
    }),
    http.patch(`${base}/requirements/:id`, async ({ request, params }) =>
      change(`PATCH requirements/${params.id}`, await request.json()),
    ),
    http.delete(`${base}/requirements/:id`, ({ params }) => change(`DELETE requirements/${params.id}`, null)),
  );
  return { ...served, state, calls };
}
