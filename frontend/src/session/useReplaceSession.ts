import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { queryKeys } from "@/api/queries";
import { createSession } from "./create-session";
import { useEndDrafts } from "./drafts";
import { clearStoredSession } from "./stored-session";

/** Leaves a deleted session for a new one. When none can be created, the start page offers to try again. */
export function useReplaceSession(oldId: string) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const endDrafts = useEndDrafts();
  return async () => {
    endDrafts();
    let next = "/";
    try {
      next = `/s/${await createSession()}/vacancy`;
    } catch {
      clearStoredSession();
    }
    await navigate(next, { replace: true });
    queryClient.removeQueries({ queryKey: queryKeys.session(oldId) });
  };
}
