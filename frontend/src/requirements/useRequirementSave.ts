import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { mutationKeys, queryKeys } from "@/api/queries";
import type { Requirements } from "@/api/types";
import { showError } from "@/lib/show-error";

export interface RequirementSave {
  send: () => Promise<Requirements>;
  /** What to tell once the server has stored the change. */
  notice?: (answer: Requirements) => string | undefined;
}

/** Stores changes one after another and puts each answer in place of the list. */
export function useRequirementSave(sessionId: string) {
  const queryClient = useQueryClient();
  const queryKey = queryKeys.requirements(sessionId);
  const mutationKey = mutationKeys.requirements(sessionId);

  const refreshDependents = (countChanged: boolean) => {
    for (const key of [queryKeys.evaluation, queryKeys.resumes, queryKeys.results]) {
      queryClient.invalidateQueries({ queryKey: key(sessionId) });
    }
    if (countChanged) {
      queryClient.invalidateQueries({ queryKey: queryKeys.session(sessionId), exact: true });
    }
  };

  const { mutate } = useMutation({
    mutationKey,
    scope: { id: "requirements" },
    mutationFn: ({ send }: RequirementSave) => send(),
    onSuccess: async (answer, { notice }) => {
      const before = queryClient.getQueryData<Requirements>(queryKey);
      // A change still waiting has its list on the screen already; this answer does not have it yet.
      if (queryClient.isMutating({ mutationKey }) === 1) {
        // A list asked for earlier must not overwrite the answer.
        await queryClient.cancelQueries({ queryKey });
        queryClient.setQueryData(queryKey, answer);
      }
      refreshDependents(before?.items.length !== answer.items.length);
      const message = notice?.(answer);
      if (message) toast(message);
    },
    onError: (error) => {
      showError(error);
      return queryClient.invalidateQueries({ queryKey });
    },
  });
  return mutate;
}
