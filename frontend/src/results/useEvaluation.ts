import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { mutationKeys, queryKeys, useEvaluationStatus } from "@/api/queries";
import type { EvaluationStatus } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { plural } from "@/lib/format";
import { showError } from "@/lib/show-error";

/** Starting an evaluation, which then goes to the results; see specs/resume-screening-prototype/ui.md section 11.8. */
export function useEvaluation(sessionId: string) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const confirm = useConfirm();

  const send = async (restart: boolean) => {
    const params = { path: { session_id: sessionId } };
    try {
      await request(client.POST("/api/sessions/{session_id}/evaluation", { params, body: { restart } }));
    } catch (error) {
      showError(error as ApiError);
      return;
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.session(sessionId) });
    await navigate(`/s/${sessionId}/results`);
  };

  const restart = async () => {
    const confirmed = await confirm({
      title: "Evaluate everyone again?",
      body: "All current scores will be deleted now and every resume will be sent to the model again.",
      confirmLabel: "Re-evaluate all",
      offerCsv: true,
      confirmOnEnter: false,
    });
    if (confirmed) await send(true);
  };

  return { start: () => send(false), restart };
}

/** Loads again what an evaluation changes: each finished resume, and at the end the ratings of the requirements too. */
function refresh(queryClient: QueryClient, sessionId: string, ended: boolean) {
  queryClient.invalidateQueries({ queryKey: queryKeys.resumes(sessionId) });
  queryClient.invalidateQueries({ queryKey: queryKeys.results(sessionId) });
  queryClient.invalidateQueries({ queryKey: queryKeys.quotes(sessionId) });
  // A change of the requirements on its way brings the list itself; the stored one may still be the old one.
  if (ended && !queryClient.isMutating({ mutationKey: mutationKeys.requirements(sessionId) })) {
    queryClient.invalidateQueries({ queryKey: queryKeys.requirements(sessionId) });
  }
}

/** Nothing is said when only waiting resumes are left: a change stopped the evaluation. */
function announceEnd({ pending, processing, failed }: EvaluationStatus) {
  if (failed > 0) toast(`Finished, ${plural(failed, "resume")} failed`);
  else if (pending + processing === 0) toast("All resumes evaluated");
}

/** Follows the evaluation on every step of the session. */
export function useEvaluationWatcher(sessionId: string) {
  const queryClient = useQueryClient();
  const { data } = useEvaluationStatus(sessionId);
  const seen = useRef(data);

  useEffect(() => {
    const before = seen.current;
    seen.current = data;
    if (!before || !data) return;
    const ended = before.running && !data.running;
    if (ended || data.done + data.failed !== before.done + before.failed) refresh(queryClient, sessionId, ended);
    if (ended) announceEnd(data);
  }, [data, sessionId, queryClient]);
}
