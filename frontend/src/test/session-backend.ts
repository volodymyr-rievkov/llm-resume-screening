import { HttpResponse, http } from "msw";
import type * as Api from "@/api/types";
import {
  buildConfig,
  buildEvaluationStatus,
  buildFileText,
  buildRequirements,
  buildResults,
  buildResume,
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
    http.get(`${base}/requirements`, () => HttpResponse.json(buildRequirements())),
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

export interface ResumesBackend extends SessionBackend {
  resumes?: Api.Resume[];
}

type Answer = () => Response | Promise<Response>;

const refusal = (code: string, message: string) => HttpResponse.json({ detail: { code, message } }, { status: 409 });

/**
 * A session with resumes. `state.texts` are the answers of the next file readings (else each file has its own
 * text), `state.add` replaces the answers of the next additions and `state.failure` refuses every other change.
 * `calls` holds the method, the path inside the session and the body of every change and file reading.
 */
export function serveResumes({ resumes = [], ...backend }: ResumesBackend = {}) {
  const session =
    backend.session ?? buildSession({ has_vacancy: true, requirement_count: 1, resume_count: resumes.length });
  const served = serveSession({ ...backend, session });
  const state: {
    session: Api.Session;
    resumes: Api.Resume[];
    evaluation: Api.EvaluationStatus;
    texts: Answer[];
    add: Answer[];
    failure?: Answer;
    reads: { evaluation: number; resumes: number; results: number };
  } = {
    session,
    resumes,
    evaluation: served.evaluation,
    texts: [],
    add: [],
    reads: { evaluation: 0, resumes: 0, results: 0 },
  };
  const calls: [string, unknown][] = [];
  const stored = new Map<string, Api.Resume>();
  const base = `/api/sessions/${session.session_id}`;
  let files = 0;
  const setResumes = (next: Api.Resume[]) => {
    state.resumes = next;
    state.session = { ...state.session, resume_count: next.length };
  };
  const add = ({ filename, text, shortened }: { filename: string; text: string; shortened: boolean }) => {
    const twin = stored.get(text);
    if (twin) return HttpResponse.json({ resume: twin, duplicate: true });
    const limit = served.config.max_resumes_per_session;
    if (state.resumes.length >= limit) {
      return refusal("resume_limit_reached", `At most ${limit} resumes per session.`);
    }
    const id = 100 + stored.size;
    const resume = buildResume({ id, filename, shortened, char_count: text.length });
    stored.set(text, resume);
    setResumes([...state.resumes, resume]);
    return HttpResponse.json({ resume, duplicate: false }, { status: 201 });
  };
  server.use(
    http.get(base, () => HttpResponse.json(state.session)),
    http.get(`${base}/results`, () => {
      state.reads.results += 1;
      return HttpResponse.json(served.results);
    }),
    http.get(`${base}/evaluation`, () => {
      state.reads.evaluation += 1;
      return HttpResponse.json(state.evaluation);
    }),
    // No quote has a place unless a test serves one.
    http.get(`${base}/resumes/:id/quotes`, () => HttpResponse.json([])),
    http.get(`${base}/resumes`, () => {
      state.reads.resumes += 1;
      return HttpResponse.json(state.resumes);
    }),
    http.post("/api/files/text", () => {
      calls.push(["POST files/text", null]);
      files += 1;
      const answer = state.texts.shift();
      return answer ? answer() : HttpResponse.json(buildFileText({ text: `Resume ${files}` }));
    }),
    http.post(`${base}/resumes`, async ({ request }) => {
      const body = (await request.json()) as Parameters<typeof add>[0];
      calls.push(["POST resumes", body]);
      const answer = state.add.shift();
      return answer ? answer() : add(body);
    }),
    http.delete(`${base}/resumes/:id`, ({ params }) => {
      calls.push([`DELETE resumes/${params.id}`, null]);
      if (state.failure) return state.failure();
      setResumes(state.resumes.filter((resume) => resume.id !== Number(params.id)));
      return new HttpResponse(null, { status: 204 });
    }),
    http.post(`${base}/evaluation`, async ({ request }) => {
      calls.push(["POST evaluation", await request.json()]);
      if (state.failure) return state.failure();
      state.evaluation = buildEvaluationStatus({ running: true, pending: state.resumes.length });
      return new HttpResponse(null, { status: 202 });
    }),
  );
  return { ...served, state, calls };
}
