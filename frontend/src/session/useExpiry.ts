import { type RefObject, useEffect, useState } from "react";
import { onSessionNotFound } from "@/api/client";
import { timeLeft } from "./activity";

/**
 * Whether the session has expired: the time is up, or the server no longer has it. It never goes back.
 * `ttlMs` is undefined until the session is loaded; `leaving` mutes both once the session is being replaced.
 */
export function useExpiry(sessionId: string, ttlMs: number | undefined, leaving: RefObject<boolean>): boolean {
  const [expired, setExpired] = useState(false);

  useEffect(
    () =>
      onSessionNotFound((id) => {
        if (id === sessionId && !leaving.current) setExpired(true);
      }),
    [sessionId, leaving],
  );

  useEffect(() => {
    if (ttlMs === undefined) return;
    const timer = setInterval(() => {
      if (timeLeft(ttlMs) <= 0 && !leaving.current) setExpired(true);
    }, 1_000);
    return () => clearInterval(timer);
  }, [ttlMs, leaving]);

  return expired;
}
