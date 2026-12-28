/** The vacancy as edited in the browser; see specs/resume-screening-prototype/ui.md sections 11.4 and 11.5. */
export interface VacancyDraft {
  name: string;
  text: string;
  /** The loaded file and the text it gave. */
  file: { name: string; text: string } | null;
}

const key = (sessionId: string) => `resume-screening.vacancy-draft.${sessionId}`;

function isDraft(value: unknown): value is VacancyDraft {
  const { name, text, file } = (value ?? {}) as Record<string, unknown>;
  const loaded = (file ?? {}) as Record<string, unknown>;
  const validFile = file === null || (typeof loaded.name === "string" && typeof loaded.text === "string");
  return typeof name === "string" && typeof text === "string" && validFile;
}

/** Runs a storage call; a full or unavailable storage leaves the draft in memory only. */
function attempt<T>(call: () => T): T | null {
  try {
    return call();
  } catch {
    return null;
  }
}

export function readVacancyDraft(sessionId: string): VacancyDraft | null {
  const value: unknown = attempt(() => JSON.parse(sessionStorage.getItem(key(sessionId)) ?? "null"));
  return isDraft(value) ? value : null;
}

export function writeVacancyDraft(sessionId: string, draft: VacancyDraft): void {
  attempt(() => sessionStorage.setItem(key(sessionId), JSON.stringify(draft)));
}

export function removeVacancyDraft(sessionId: string): void {
  attempt(() => sessionStorage.removeItem(key(sessionId)));
}
