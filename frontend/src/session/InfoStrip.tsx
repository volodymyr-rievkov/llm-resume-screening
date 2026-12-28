import { toast } from "sonner";
import { useSession } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { formatTimeLeft, plural } from "@/lib/format";
import { showError } from "@/lib/show-error";
import { useResultsDownload } from "@/results/results-file";
import { useTimeLeft } from "./activity";

const LAST_HOUR_MS = 3_600_000;
const LINK = "h-auto p-0 font-semibold text-accent-dark underline underline-offset-3";

export function InfoStrip({ sessionId, ttlSeconds }: { sessionId: string; ttlSeconds: number }) {
  const left = useTimeLeft(ttlSeconds * 1_000);
  const session = useSession(sessionId);
  // Loaded here and not in the last hour: any request of the session would start the countdown again.
  const csv = useResultsDownload(sessionId);
  const soon = left < LAST_HOUR_MS;

  const keep = async () => {
    const { error } = await session.refetch();
    if (error) showError(error);
    else toast("Session extended");
  };

  return (
    <div className={`border-b border-line text-sm ${soon ? "bg-warn-soft text-warn" : "bg-surface text-muted"}`}>
      <div className="mx-auto flex min-h-11 max-w-[1180px] flex-wrap items-center justify-between gap-x-6 gap-y-1 px-6 py-2">
        <span>
          <b className={`font-semibold ${soon ? "text-warn" : "text-ink"}`}>Use test data only.</b> Personal details are
          not hidden: resume text goes to the model provider as is.
        </span>
        <span className="flex flex-wrap items-center gap-2.5 whitespace-nowrap">
          <span title={`Any action starts the ${plural(ttlSeconds / 3_600, "hour")} again`}>
            Session data will be deleted in{" "}
            <b className={`font-semibold tabular-nums ${soon ? "text-warn" : "text-ink"}`}>{formatTimeLeft(left)}</b>
          </span>
          {soon && (
            <Button variant="link" className={LINK} onClick={keep}>
              Keep it
            </Button>
          )}
          {soon && csv.available && (
            <Button variant="link" className={LINK} onClick={csv.download}>
              Download CSV
            </Button>
          )}
        </span>
      </div>
    </div>
  );
}
