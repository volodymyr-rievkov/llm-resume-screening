import { act } from "@testing-library/react";
import { vi } from "vitest";

/**
 * Fakes the date and intervals only, so MSW, user-event and `waitFor` keep their real timeouts.
 * Call `vi.useRealTimers()` after the test.
 */
export function useFakeClock() {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
}

/** Moves the fake clock on; `ms` is at least one second, the last of which ticks the intervals. */
export async function advance(ms: number) {
  await act(async () => {
    vi.setSystemTime(Date.now() + ms - 1_000);
    await vi.advanceTimersByTimeAsync(1_000);
  });
}
