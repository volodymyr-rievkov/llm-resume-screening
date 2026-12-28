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

/** A file that exists only in the browser: it is not, or not yet, a resume of the session. */
export type LocalFile = { key: string; name: string } & (
  | { state: "reading" }
  | { state: "too_long"; text: string; over: number }
  | { state: "duplicate"; of: string }
  | { state: "rejected"; reason: string }
);

export type UploadOutcome = "added" | "duplicate" | "rejected" | "too_long";

/** What the uploads of a session share, whichever page is open. */
export interface UploadQueue {
  tail: Promise<void>;
  waiting: number;
  outcomes: UploadOutcome[];
  keys: number;
  /** The session is over: its data is gone, or goes now. */
  ended: boolean;
  /** The pages of the session are not on the screen any more. */
  away: boolean;
}

export const isStopped = (queue: UploadQueue) => queue.ended || queue.away;

function useUploadFiles() {
  const [files, setFiles] = useState<LocalFile[]>([]);
  const queue = useRef<UploadQueue>({
    tail: Promise.resolve(),
    waiting: 0,
    outcomes: [],
    keys: 0,
    ended: false,
    away: false,
  });
  const end = useCallback(() => {
    queue.current.ended = true;
  }, []);

  useEffect(() => {
    const current = queue.current;
    current.away = false;
    return () => {
      current.away = true;
    };
  }, []);

  return { files, setFiles, queue: queue.current, end };
}

type Drafts = ReturnType<typeof useStoredVacancyDraft> & { uploads: ReturnType<typeof useUploadFiles> };

const DraftsContext = createContext<Drafts | null>(null);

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

/** The files being added and the queue that adds them. */
export function useUploadStore() {
  const { files, setFiles, queue } = useDrafts().uploads;
  return { files, setFiles, queue };
}

/** Removes what the browser keeps of the session, stores nothing more and stops the uploads. */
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
  const { draft, setDraft, end: endDraft } = useStoredVacancyDraft(sessionId);
  const uploads = useUploadFiles();
  const endUploads = uploads.end;
  const end = useCallback(() => {
    endDraft();
    endUploads();
  }, [endDraft, endUploads]);
  const value = useMemo(() => ({ draft, setDraft, end, uploads }), [draft, setDraft, end, uploads]);

  useEffect(() => {
    if (expired) end();
  }, [expired, end]);

  return <DraftsContext value={value}>{children}</DraftsContext>;
}
