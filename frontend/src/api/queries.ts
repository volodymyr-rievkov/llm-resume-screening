import { useIsMutating, useQuery } from "@tanstack/react-query";
import { client, request } from "./client";
import type { ApiError } from "./errors";

declare module "@tanstack/react-query" {
  interface Register {
    defaultError: ApiError;
  }
}

const POLL_INTERVAL_MS = 1_000;

const sessionKey = (id: string) => ["session", id] as const;

/** The key of the session is a prefix of all its keys, so it invalidates everything of the session. */
export const queryKeys = {
  config: ["config"] as const,
  session: sessionKey,
  vacancy: (id: string) => [...sessionKey(id), "vacancy"] as const,
  requirements: (id: string) => [...sessionKey(id), "requirements"] as const,
  resumes: (id: string) => [...sessionKey(id), "resumes"] as const,
  resumeText: (id: string, resumeId: number) => [...sessionKey(id), "resume-text", resumeId] as const,
  quotes: (id: string) => [...sessionKey(id), "quotes"] as const,
  quoteLocations: (id: string, resumeId: number) => [...sessionKey(id), "quotes", resumeId] as const,
  evaluation: (id: string) => [...sessionKey(id), "evaluation"] as const,
  results: (id: string) => [...sessionKey(id), "results"] as const,
};

export const mutationKeys = {
  extraction: (id: string) => ["extraction", id] as const,
  requirements: (id: string) => ["requirements", id] as const,
};

const inSession = (id: string) => ({ params: { path: { session_id: id } } });

export function useConfig() {
  return useQuery({
    queryKey: queryKeys.config,
    queryFn: () => request(client.GET("/api/config")),
    staleTime: Number.POSITIVE_INFINITY,
  });
}

export function useSession(id: string) {
  // Asked again during an extraction of this page too: only the server says that it is running.
  const extracting = useIsMutating({ mutationKey: mutationKeys.extraction(id) }) > 0;
  return useQuery({
    queryKey: queryKeys.session(id),
    queryFn: () => request(client.GET("/api/sessions/{session_id}", inSession(id))),
    refetchInterval: (query) => (extracting || query.state.data?.extracting ? POLL_INTERVAL_MS : false),
  });
}

export function useVacancy(id: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.vacancy(id),
    queryFn: () => request(client.GET("/api/sessions/{session_id}/vacancy", inSession(id))),
    enabled,
  });
}

export function useRequirements(id: string) {
  return useQuery({
    queryKey: queryKeys.requirements(id),
    queryFn: () => request(client.GET("/api/sessions/{session_id}/requirements", inSession(id))),
  });
}

export function useResumes(id: string) {
  return useQuery({
    queryKey: queryKeys.resumes(id),
    queryFn: () => request(client.GET("/api/sessions/{session_id}/resumes", inSession(id))),
  });
}

export function useResumeText(id: string, resumeId: number) {
  return useQuery({
    queryKey: queryKeys.resumeText(id, resumeId),
    queryFn: () =>
      request(
        client.GET("/api/sessions/{session_id}/resumes/{resume_id}/text", {
          params: { path: { session_id: id, resume_id: resumeId } },
        }),
      ),
    staleTime: Number.POSITIVE_INFINITY,
  });
}

export function useQuoteLocations(id: string, resumeId: number, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.quoteLocations(id, resumeId),
    queryFn: () =>
      request(
        client.GET("/api/sessions/{session_id}/resumes/{resume_id}/quotes", {
          params: { path: { session_id: id, resume_id: resumeId } },
        }),
      ),
    enabled,
  });
}

export function useEvaluationStatus(id: string) {
  return useQuery({
    queryKey: queryKeys.evaluation(id),
    queryFn: () => request(client.GET("/api/sessions/{session_id}/evaluation", inSession(id))),
    refetchInterval: (query) => (query.state.data?.running ? POLL_INTERVAL_MS : false),
  });
}

export function useResults(id: string) {
  return useQuery({
    queryKey: queryKeys.results(id),
    queryFn: () => request(client.GET("/api/sessions/{session_id}/results", inSession(id))),
  });
}
