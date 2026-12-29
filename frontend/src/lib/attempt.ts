/** Runs a call of the browser's storage; `null` when the storage is full or blocked. */
export function attempt<T>(call: () => T): T | null {
  try {
    return call();
  } catch {
    return null;
  }
}
