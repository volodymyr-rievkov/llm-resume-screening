const SECOND_MS = 1_000;
const MINUTE_MS = 60 * SECOND_MS;
const MEGABYTE = 1_048_576;

export function formatNumber(value: number): string {
  return value.toLocaleString("en");
}

/** "1 hour", "2 hours": for words with a regular plural. */
export function plural(count: number, word: string): string {
  return `${formatNumber(count)} ${word}${count === 1 ? "" : "s"}`;
}

export function formatMegabytes(bytes: number): string {
  return `${formatNumber(Math.round((bytes / MEGABYTE) * 10) / 10)} MB`;
}

/** "23 h 59 min", "12 min" or "20 s", rounded up; never below zero. */
export function formatTimeLeft(ms: number): string {
  const left = Math.max(0, ms);
  if (left < MINUTE_MS) return `${Math.ceil(left / SECOND_MS)} s`;
  const minutes = Math.ceil(left / MINUTE_MS);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
