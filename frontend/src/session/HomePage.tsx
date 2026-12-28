import { useQuery } from "@tanstack/react-query";
import { Navigate } from "react-router";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { LoadError } from "@/components/LoadError";
import { Spinner } from "@/components/Spinner";
import { createSession } from "./create-session";
import { readStoredSession } from "./stored-session";
import { removeVacancyDraft } from "./vacancy-draft-storage";

/** The path of the stored session, or of a new one when there is none or the server no longer has it. */
async function enterSession(): Promise<string> {
  const stored = readStoredSession();
  if (stored) {
    try {
      const session = await request(
        client.GET("/api/sessions/{session_id}", { params: { path: { session_id: stored } } }),
      );
      return `/s/${stored}/${session.requirement_count > 0 ? "requirements" : "vacancy"}`;
    } catch (error) {
      if ((error as ApiError).status !== 404) throw error;
      removeVacancyDraft(stored); // expired: nothing of it stays in the browser
    }
  }
  return `/s/${await createSession()}/vacancy`;
}

export function HomePage() {
  // A query, not an effect: the double effects of development then still create one session.
  const entry = useQuery({ queryKey: ["entry"], queryFn: enterSession, gcTime: 0 });

  if (entry.data) return <Navigate to={entry.data} replace />;
  if (entry.error && !entry.isFetching) return <LoadError error={entry.error} onRetry={() => entry.refetch()} />;
  return <Spinner />;
}
