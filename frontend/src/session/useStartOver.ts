import type { RefObject } from "react";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { useEvaluationStatus, useSession } from "@/api/queries";
import { useConfirm } from "@/components/ConfirmProvider";
import { showError } from "@/lib/show-error";
import { useReplaceSession } from "./useReplaceSession";

const BODY = "The vacancy, requirements, resumes and scores will be deleted. This cannot be undone.";

/**
 * Deletes the session and opens a new one, once the user confirms.
 * `leaving` is set from the confirmation on: the old session is then no longer listened to.
 */
export function useStartOver(sessionId: string, leaving: RefObject<boolean>) {
  const confirm = useConfirm();
  const session = useSession(sessionId);
  const evaluation = useEvaluationStatus(sessionId);
  const replaceSession = useReplaceSession(sessionId);

  return async () => {
    if (leaving.current) return;
    const running = session.data?.extracting || evaluation.data?.running;
    const confirmed = await confirm({
      title: "Start a new screening?",
      body: running ? `${BODY} The running work will stop.` : BODY,
      confirmLabel: "Delete and start new",
      destructive: true,
      offerCsv: true,
      confirmOnEnter: false,
      endsSession: true,
    });
    if (!confirmed) return;
    leaving.current = true;
    try {
      await request(client.DELETE("/api/sessions/{session_id}", { params: { path: { session_id: sessionId } } }));
    } catch (error) {
      if ((error as ApiError).status !== 404) {
        leaving.current = false;
        showError(error as ApiError);
        return;
      }
    }
    await replaceSession();
  };
}
