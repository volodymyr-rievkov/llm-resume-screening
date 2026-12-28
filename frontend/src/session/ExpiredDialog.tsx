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
import { useReplaceSession } from "./useReplaceSession";

/** The only way out of an expired session: it has no close and no Escape. */
export function ExpiredDialog({ sessionId, ttlSeconds }: { sessionId: string; ttlSeconds: number }) {
  const replaceSession = useReplaceSession(sessionId);
  const [starting, setStarting] = useState(false);

  const startNew = () => {
    setStarting(true);
    clearStoredSession();
    return replaceSession();
  };

  return (
    <AlertDialog open>
      <AlertDialogContent className="gap-2 rounded-2xl p-6 data-[size=default]:max-w-[min(480px,92vw)] data-[size=default]:sm:max-w-[480px]">
        <AlertDialogTitle className="text-lg font-semibold">The session has expired</AlertDialogTitle>
        <AlertDialogDescription className="text-[15px]">
          Its data was deleted after {plural(ttlSeconds / 3_600, "hour")} without activity. You can start with a new
          vacancy.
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
