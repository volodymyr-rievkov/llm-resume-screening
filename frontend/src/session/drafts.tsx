import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { readVacancyDraft, removeVacancyDraft, type VacancyDraft, writeVacancyDraft } from "./vacancy-draft-storage";

const WRITE_DELAY_MS = 300;

type DraftUpdate = VacancyDraft | null | ((draft: VacancyDraft | null) => VacancyDraft | null);

/** The vacancy draft, kept in the session storage until it is dropped or the session ends. */
function useStoredVacancyDraft(sessionId: string) {
  const [draft, setState] = useState(() => readVacancyDraft(sessionId));
  const latest = useRef(draft);
  const ended = useRef(false);

  const write = useCallback(() => {
    if (!ended.current && latest.current) writeVacancyDraft(sessionId, latest.current);
  }, [sessionId]);
  const setDraft = useCallback(
    (update: DraftUpdate) => {
      latest.current = typeof update === "function" ? update(latest.current) : update;
      setState(latest.current);
      if (latest.current === null) removeVacancyDraft(sessionId);
    },
    [sessionId],
  );
  const end = useCallback(() => {
    ended.current = true;
    removeVacancyDraft(sessionId);
  }, [sessionId]);

  useEffect(() => {
    if (draft === null) return;
    const timer = setTimeout(write, WRITE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [draft, write]);
  useEffect(() => {
    window.addEventListener("pagehide", write);
    return () => window.removeEventListener("pagehide", write);
  }, [write]);

  return { draft, setDraft, end };
}

const DraftsContext = createContext<ReturnType<typeof useStoredVacancyDraft> | null>(null);

function useDrafts() {
  const drafts = useContext(DraftsContext);
  if (!drafts) throw new Error("useDrafts needs a DraftsProvider.");
  return drafts;
}

/** The vacancy draft and how to change it; `null` drops it and its stored copy. */
export function useVacancyDraft() {
  const { draft, setDraft } = useDrafts();
  return { draft, setDraft };
}

/** Removes what the browser keeps of the session and stores nothing more. */
export function useEndDrafts() {
  return useDrafts().end;
}

interface DraftsProviderProps {
  sessionId: string;
  expired: boolean;
  children: ReactNode;
}

/** Browser-only state that survives a change of step. */
export function DraftsProvider({ sessionId, expired, children }: DraftsProviderProps) {
  const { draft, setDraft, end } = useStoredVacancyDraft(sessionId);
  const value = useMemo(() => ({ draft, setDraft, end }), [draft, setDraft, end]);

  useEffect(() => {
    if (expired) end();
  }, [expired, end]);

  return <DraftsContext value={value}>{children}</DraftsContext>;
}
