import { Loader2Icon } from "lucide-react";
import type { EvaluationStatus, PendingCandidate } from "@/api/types";
import { Tag } from "@/components/Tag";
import { Button } from "@/components/ui/button";
import { plural } from "@/lib/format";

const BOX = "mb-5.5 rounded-xl border border-line bg-surface px-4 py-3.5";
const BAR_LABEL = "Evaluating resumes";

/** How far the running evaluation is; `stalled` when that is only what was known last. */
export function ProgressBox({ status, stalled }: { status: EvaluationStatus; stalled: boolean }) {
  const total = status.pending + status.processing + status.done + status.failed;
  return (
    <div className={BOX}>
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <b className="flex items-center gap-2 font-semibold">
          {!stalled && <Loader2Icon aria-hidden="true" className="size-4 animate-spin" />}
          {BAR_LABEL}
        </b>
        <span className="text-muted tabular-nums">
          {status.done} of {total} done
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={BAR_LABEL}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={status.done}
        className="mt-2.5 h-1.5 overflow-hidden rounded-md bg-line"
      >
        <div
          className="h-full bg-grad transition-[width] duration-400"
          style={{ width: `${(status.done / total) * 100}%` }}
        />
      </div>
    </div>
  );
}

interface WaitingBoxProps {
  resumes: PendingCandidate[];
  onEvaluate: () => void;
}

/** The resumes without a result while nothing runs, with why the failed ones have none. */
export function WaitingBox({ resumes, onEvaluate }: WaitingBoxProps) {
  const failed = resumes.filter((resume) => resume.status === "failed");
  return (
    <div className={BOX}>
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <b className="font-semibold">{plural(resumes.length, "resume")} not evaluated</b>
        <Button onClick={onEvaluate}>
          {failed.length === resumes.length ? "Try again" : `Evaluate ${plural(resumes.length, "resume")}`}
        </Button>
      </div>
      {failed.length > 0 && (
        <ul aria-label="Failed resumes" className="mt-2.5 text-sm">
          {failed.map((resume) => (
            <li key={resume.resume_id} className="flex flex-wrap items-center gap-x-2.5 py-1">
              <span className="min-w-0 wrap-anywhere">{resume.filename}</span>
              <Tag tone="bad">{resume.error}</Tag>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
