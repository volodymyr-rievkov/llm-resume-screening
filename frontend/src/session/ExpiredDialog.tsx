import { useState } from "react";
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { plural } from "@/lib/format";
import { clearStoredSession } from "./stored-session";
import type { ExpiryReason } from "./useExpiry";
import { useReplaceSession } from "./useReplaceSession";

const TEXTS: Record<ExpiryReason, { title: string; body: (ttlSeconds: number) => string }> = {
  time: {
    title: "The session has expired",
    body: (ttlSeconds) => `Its data was deleted after ${plural(ttlSeconds / 3_600, "hour")} without activity.`,
  },
  gone: { title: "The session no longer exists", body: () => "It has expired or was deleted." },
};

interface ExpiredDialogProps {
  sessionId: string;
  ttlSeconds: number;
  reason: ExpiryReason;
}

/** The only way out of a session that is gone: it has no close and no Escape. */
export function ExpiredDialog({ sessionId, ttlSeconds, reason }: ExpiredDialogProps) {
  const replaceSession = useReplaceSession(sessionId);
  const [starting, setStarting] = useState(false);
  const { title, body } = TEXTS[reason];

  const startNew = () => {
    setStarting(true);
    clearStoredSession();
    return replaceSession();
  };

  return (
    <AlertDialog open>
      <AlertDialogContent className="gap-2 rounded-2xl p-6 data-[size=default]:max-w-[min(480px,92vw)] data-[size=default]:sm:max-w-[480px]">
        <AlertDialogTitle className="text-lg font-semibold">{title}</AlertDialogTitle>
        <AlertDialogDescription className="text-[15px]">
          {body(ttlSeconds)} You can start with a new vacancy.
        </AlertDialogDescription>
        <div className="mt-3.5 flex justify-end">
          <Button disabled={starting} onClick={startNew}>
            Start a new session
          </Button>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
