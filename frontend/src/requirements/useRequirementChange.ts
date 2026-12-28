import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import type { ApiError } from "@/api/errors";
import { mutationKeys, queryKeys, useEvaluationStatus } from "@/api/queries";
import type { EvaluationStatus } from "@/api/types";
import { type ConfirmOptions, useConfirm } from "@/components/ConfirmProvider";
import { formatNumber } from "@/lib/format";
import { showError } from "@/lib/show-error";

export interface RequirementChange {
  /** The change adds something that the evaluated candidates may have no rating for. */
  needsRating: boolean;
  apply: () => void | Promise<void>;
}

function stopQuestion({ done, pending, processing, failed }: EvaluationStatus): ConfirmOptions {
  const total = done + pending + processing + failed;
  return {
    title: `Evaluation is running: ${formatNumber(done)} of ${formatNumber(total)} done`,
    body: "Keep evaluating to get results for the current requirements first; this change is not applied. Or stop now and edit: finished ratings stay and no more tokens are spent.",
    confirmLabel: "Stop and edit",
    cancelLabel: "Keep evaluating",
    confirmOnEnter: false,
  };
}

const RATING_QUESTION: ConfirmOptions = {
  title: "Candidates will need a new evaluation",
  body: "This change adds something that has not been rated yet. Only the missing ratings will be requested. Download the current results first if you need them.",
  confirmLabel: "Apply change",
  offerCsv: true,
};

/** What has to be asked before a change, if anything. */
function questionFor(status: EvaluationStatus, needsRating: boolean): ConfirmOptions | null {
  if (status.running) return stopQuestion(status);
  return needsRating && status.done > 0 ? RATING_QUESTION : null;
}

/** The status the question depends on, waited for when it is not there yet; a failed load is shown. */
async function loadStatus(evaluation: ReturnType<typeof useEvaluationStatus>) {
  if (evaluation.data) return evaluation.data;
  const { data, error } = await evaluation.refetch({ cancelRefetch: false });
  if (!data) showError(error as ApiError);
  return data;
}

/** An evaluation that ends adds ratings, which the requirements and the results tell about. */
function useRefreshAfterEvaluation(sessionId: string, running: boolean | undefined) {
  const queryClient = useQueryClient();
  const wasRunning = useRef(running);

  useEffect(() => {
    if (wasRunning.current && running === false) {
      // A change on its way brings the list itself; the stored one may still be the old one.
      if (!queryClient.isMutating({ mutationKey: mutationKeys.requirements(sessionId) })) {
        queryClient.invalidateQueries({ queryKey: queryKeys.requirements(sessionId) });
      }
      queryClient.invalidateQueries({ queryKey: queryKeys.results(sessionId) });
    }
    wasRunning.current = running;
  }, [running, sessionId, queryClient]);
}

/** The one path of every change of the requirements: `run` resolves to whether it was applied. */
export function useRequirementChange(sessionId: string) {
  const evaluation = useEvaluationStatus(sessionId);
  const confirm = useConfirm();
  useRefreshAfterEvaluation(sessionId, evaluation.data?.running);

  const run = async ({ needsRating, apply }: RequirementChange) => {
    const status = await loadStatus(evaluation);
    if (!status) return false;
    const question = questionFor(status, needsRating);
    if (question && !(await confirm(question))) return false;
    await apply();
    return true;
  };

  return { run };
}
