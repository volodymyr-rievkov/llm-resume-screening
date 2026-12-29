import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { mutationKeys, queryKeys, useEvaluationStatus } from "@/api/queries";
import type { VacancyText } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { plural } from "@/lib/format";
import { useVacancyDraft } from "@/session/drafts";
import { useLoaded } from "@/session/useLoaded";

/** Drops the draft and opens the requirements, once the session is up to date. */
function useOpenRequirements(sessionId: string) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { setDraft } = useVacancyDraft();
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.session(sessionId) });
  const open = async () => {
    await refresh();
    setDraft(null);
    await navigate(`/s/${sessionId}/requirements`);
  };
  return { refresh, open };
}

/** The extraction this page started; it goes on and is remembered when the step changes. */
function useOwnExtraction(sessionId: string) {
  const { refresh, open } = useOpenRequirements(sessionId);
  const mutationKey = mutationKeys.extraction(sessionId);
  const attempt = useMutationState({ filters: { mutationKey }, select: (mutation) => mutation.state }).at(-1);
  const params = { path: { session_id: sessionId } };
  const { mutate } = useMutation({
    mutationKey,
    mutationFn: async ({ name, text }: VacancyText) => {
      // Always `replace`: the user has been asked before.
      await request(client.PUT("/api/sessions/{session_id}/vacancy", { params, body: { name, text, replace: true } }));
      return request(
        client.POST("/api/sessions/{session_id}/requirements/extract", { params, body: { replace: true } }),
      );
    },
    onSuccess: async ({ items }) => {
      await open();
      toast(`${plural(items.length, "requirement")} extracted`);
    },
    // A new vacancy drops the old requirements even when the extraction then fails.
    onError: (error) => (error.code === "session_not_found" ? undefined : refresh()),
  });
  const error = attempt?.status === "error" ? (attempt.error as ApiError) : null;
  const failure = error && error.code !== "session_not_found" ? error.message : null;
  return { pending: attempt?.status === "pending", failure, mutate };
}

/** Follows an extraction this page did not start, such as one from before a reload; returns whether it has failed. */
function useEarlierExtraction(sessionId: string, ownPending: boolean) {
  const { session } = useLoaded();
  const { open } = useOpenRequirements(sessionId);
  const [failed, setFailed] = useState(false);
  const watching = useRef(false);
  const finish = useEffectEvent(() => {
    if (session.extraction_failed || session.requirement_count === 0) setFailed(true);
    else open();
  });

  useEffect(() => {
    if (ownPending) watching.current = false;
    else if (session.extracting) watching.current = true;
    else if (watching.current) {
      watching.current = false;
      finish();
    }
  }, [ownPending, session.extracting]);

  return { failed: failed || session.extraction_failed, forget: () => setFailed(false) };
}

export function useExtraction(sessionId: string) {
  const { session } = useLoaded();
  const evaluation = useEvaluationStatus(sessionId);
  const confirm = useConfirm();
  const own = useOwnExtraction(sessionId);
  const earlier = useEarlierExtraction(sessionId, own.pending);
  const replaces = session.requirement_count > 0;
  const running = own.pending || session.extracting;
  const earlierFailure = earlier.failed && !running ? "The requirements could not be extracted." : null;

  /** The same action without a question, for "Try again". */
  const retry = ({ name, text }: VacancyText) => {
    earlier.forget();
    own.mutate({ name, text });
  };

  const mayReplace = async () => {
    if (!replaces) return true;
    const body = "The current requirements, including your edits and all scores, will be lost. Resumes stay.";
    return confirm({
      title: "Replace all requirements?",
      body: evaluation.data?.running ? `${body} The running evaluation will stop.` : body,
      confirmLabel: "Re-extract",
      offerCsv: true,
    });
  };

  const extract = async (vacancy: VacancyText) => {
    if (await mayReplace()) retry(vacancy);
  };

  return {
    running,
    failure: own.failure ?? earlierFailure,
    label: replaces ? "Re-extract requirements" : "Extract requirements",
    extract,
    retry,
  };
}
