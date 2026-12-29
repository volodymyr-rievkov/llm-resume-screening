import { waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { advance, useFakeClock } from "@/test/clock";
import {
  buildConfig,
  buildEvaluationStatus,
  buildRequirements,
  buildResults,
  buildResume,
  buildResumeText,
  buildSession,
  buildVacancyText,
} from "@/test/factories";
import { renderQuery } from "@/test/render";
import { server } from "@/test/server";
import {
  queryKeys,
  useConfig,
  useEvaluationStatus,
  useRequirements,
  useResults,
  useResumes,
  useResumeText,
  useSession,
  useVacancy,
} from "./queries";

const base = "/api/sessions/session-1";

it.each([
  ["config", "/api/config", buildConfig(), () => useConfig(), ["config"]],
  ["session", base, buildSession(), () => useSession("session-1"), ["session", "session-1"]],
  [
    "vacancy",
    `${base}/vacancy`,
    buildVacancyText(),
    () => useVacancy("session-1", true),
    ["session", "session-1", "vacancy"],
  ],
  [
    "requirements",
    `${base}/requirements`,
    buildRequirements(),
    () => useRequirements("session-1"),
    ["session", "session-1", "requirements"],
  ],
  ["resumes", `${base}/resumes`, [buildResume()], () => useResumes("session-1"), ["session", "session-1", "resumes"]],
  [
    "resume text",
    `${base}/resumes/7/text`,
    buildResumeText(),
    () => useResumeText("session-1", 7),
    ["session", "session-1", "resume-text", 7],
  ],
  [
    "evaluation status",
    `${base}/evaluation`,
    buildEvaluationStatus(),
    () => useEvaluationStatus("session-1"),
    ["session", "session-1", "evaluation"],
  ],
  ["results", `${base}/results`, buildResults(), () => useResults("session-1"), ["session", "session-1", "results"]],
])("loads the %s under its key", async (_name, path, body, hook, key) => {
  server.use(http.get(path, () => HttpResponse.json(body)));

  const { result, queryClient } = renderQuery<{ data?: unknown }>(hook);

  await waitFor(() => expect(result.current.data).toEqual(body));
  expect(queryClient.getQueryData(key)).toEqual(body);
});

it("has every session key under the key of the session", () => {
  const prefix = queryKeys.session("session-1");

  for (const key of [
    queryKeys.vacancy("session-1"),
    queryKeys.requirements("session-1"),
    queryKeys.resumes("session-1"),
    queryKeys.resumeText("session-1", 7),
    queryKeys.evaluation("session-1"),
    queryKeys.results("session-1"),
  ]) {
    expect(key.slice(0, prefix.length)).toEqual(prefix);
  }
});

it("does not load the vacancy while it is disabled", () => {
  const { result } = renderQuery(() => useVacancy("session-1", false));

  expect(result.current.fetchStatus).toBe("idle");
});

describe("polling", () => {
  it.each([
    ["session", base, [buildSession({ extracting: true }), buildSession()], () => useSession("session-1")],
    [
      "evaluation status",
      `${base}/evaluation`,
      [buildEvaluationStatus({ running: true }), buildEvaluationStatus()],
      () => useEvaluationStatus("session-1"),
    ],
  ])("asks for the %s every second while the work runs", async (_name, path, [running, finished], hook) => {
    useFakeClock();
    let requests = 0;
    server.use(
      http.get(path, () => {
        requests += 1;
        return HttpResponse.json(requests === 1 ? running : finished);
      }),
    );
    const { result } = renderQuery<{ data?: unknown }>(hook);
    // `vi.waitFor`: a hook changes no DOM, so the other `waitFor` would wait for the faked interval.
    await vi.waitFor(() => expect(result.current.data).toEqual(running));

    await advance(1_000);
    await vi.waitFor(() => expect(result.current.data).toEqual(finished));
    await advance(5_000);

    expect(requests).toBe(2);
  });
});
