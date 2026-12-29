import { useQueryClient } from "@tanstack/react-query";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queries";
import type { Resume } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { nextFocus } from "@/lib/next-focus";
import { showError } from "@/lib/show-error";

/** Removes a resume; only one that has a score to lose is asked about. */
export function useRemoveResume(sessionId: string) {
  const queryClient = useQueryClient();
  const confirm = useConfirm();

  return async ({ id, filename, status }: Resume) => {
    const focusNext = nextFocus(document.activeElement as Element);
    const confirmed =
      status !== "done" ||
      (await confirm({
        title: `Remove ${filename}?`,
        body: "The candidate's score will be lost.",
        confirmLabel: "Remove",
        destructive: true,
      }));
    if (!confirmed) return;
    const params = { path: { session_id: sessionId, resume_id: id } };
    const reload = () => queryClient.invalidateQueries({ queryKey: queryKeys.session(sessionId) });
    try {
      await request(client.DELETE("/api/sessions/{session_id}/resumes/{resume_id}", { params }));
    } catch (error) {
      showError(error as ApiError);
      return reload();
    }
    await reload();
    focusNext();
  };
}
