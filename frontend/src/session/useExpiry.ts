import { type RefObject, useEffect, useState } from "react";
import { onSessionNotFound } from "@/api/client";
import { timeLeft } from "./activity";

const EXPIRY_CHECK_MS = 10_000;

/** Why the session is gone: its time was up, or it was deleted before that. */
export type ExpiryReason = "time" | "gone";

/**
 * Why the server no longer has the session, or null while it has. It never goes back.
 * Time that is up is only a reason to `check`: another tab may have extended the session.
 * `ttlMs` is undefined until the session is loaded; `leaving` mutes it once the session is being replaced.
 */
export function useExpiry(
  sessionId: string,
  ttlMs: number | undefined,
  leaving: RefObject<boolean>,
  check: () => Promise<unknown>,
): ExpiryReason | null {
  const [reason, setReason] = useState<ExpiryReason | null>(null);

  useEffect(
    () =>
      onSessionNotFound((id) => {
        if (id !== sessionId || leaving.current) return;
        const timeIsUp = ttlMs !== undefined && timeLeft(ttlMs) <= 0;
        setReason((known) => known ?? (timeIsUp ? "time" : "gone"));
      }),
    [sessionId, ttlMs, leaving],
  );

  useEffect(() => {
    if (ttlMs === undefined || reason) return;
    let checking = false;
    let lastCheck = Number.NEGATIVE_INFINITY;
    const timer = setInterval(async () => {
      if (checking || leaving.current || timeLeft(ttlMs) > 0 || Date.now() - lastCheck < EXPIRY_CHECK_MS) return;
      checking = true;
      lastCheck = Date.now();
      await check();
      checking = false;
    }, 1_000);
    return () => clearInterval(timer);
  }, [ttlMs, reason, leaving, check]);

  return reason;
}
