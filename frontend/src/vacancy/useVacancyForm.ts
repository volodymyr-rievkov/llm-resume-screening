import { useQueryClient } from "@tanstack/react-query";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { queryKeys, useVacancy } from "@/api/queries";
import type { VacancyText } from "@/api/types";
import { showError } from "@/lib/show-error";
import { useVacancyDraft } from "@/session/drafts";
import { useLoaded } from "@/session/useLoaded";
import type { VacancyDraft } from "@/session/vacancy-draft-storage";

/** What the editor shows: the draft, else the stored vacancy, else nothing. */
export function useVacancyForm(sessionId: string) {
  const { session } = useLoaded();
  const { draft, setDraft } = useVacancyDraft();
  const query = useVacancy(sessionId, session.has_vacancy);
  const queryClient = useQueryClient();
  const stored = session.has_vacancy ? query.data : undefined;
  const value: VacancyDraft = draft ?? { name: stored?.name ?? "", text: stored?.text ?? "", file: null };
  const changedFile = value.file !== null && value.text !== value.file.text;
  const changedStored = session.requirement_count > 0 && stored !== undefined && value.text !== stored.text;

  const saveName = async () => {
    const sent = value.name;
    if (!stored || sent === stored.name) return;
    try {
      const { name } = await request(
        client.PATCH("/api/sessions/{session_id}/vacancy", {
          params: { path: { session_id: sessionId } },
          body: { name: sent },
        }),
      );
      // Only the name: the text may have been replaced while the answer was on its way.
      queryClient.setQueryData<VacancyText>(queryKeys.vacancy(sessionId), (old) => ({ ...(old as VacancyText), name }));
      setDraft((current) => (current?.name === sent ? { ...current, name } : current));
    } catch (error) {
      showError(error as ApiError);
    }
  };

  return {
    value,
    edited: changedFile || changedStored,
    /** Set while the stored vacancy that the editor needs is not there. */
    missing: draft === null && session.has_vacancy && !stored ? query : null,
    edit: (changes: Partial<VacancyDraft>) => setDraft({ ...value, ...changes }),
    saveName,
  };
}

export type VacancyForm = ReturnType<typeof useVacancyForm>;
