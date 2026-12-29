import { useEffect, useState } from "react";
import { onSessionResponse } from "@/api/client";

let lastActivity = Date.now();

/** Every answer of the session extends it on the server, so the countdown starts again. */
export function markActivity() {
  lastActivity = Date.now();
}

onSessionResponse(markActivity);

export const timeLeft = (ttlMs: number) => ttlMs - (Date.now() - lastActivity);

/** The milliseconds until the session expires, rendered again every second. */
export function useTimeLeft(ttlMs: number): number {
  const [, setTicks] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setTicks((ticks) => ticks + 1), 1_000);
    return () => clearInterval(timer);
  }, []);
  return timeLeft(ttlMs);
}
