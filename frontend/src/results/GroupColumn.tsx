import { useId } from "react";
import type { Candidate, Group } from "@/api/types";
import { CandidateCard } from "./CandidateCard";

/** The groups in the order of their columns; see docs/specs/resume-screening-prototype/ui.md section 11.9. */
export const GROUPS: Record<Group, { title: string; explain: string; border: string; head: string }> = {
  all_critical_met: {
    title: "All critical met",
    explain: "Every critical requirement is fully confirmed.",
    border: "border-good",
    head: "bg-good-soft",
  },
  critical_partly_met: {
    title: "Partly met",
    explain: "At least one critical requirement is only partly confirmed.",
    border: "border-warn-mark",
    head: "bg-warn-soft",
  },
  critical_not_found: {
    title: "Not met",
    explain: "At least one critical requirement was not found.",
    border: "border-bad",
    head: "bg-bad-soft",
  },
};

export function EmptyList({ text }: { text: string }) {
  return <p className="rounded-[14px] border border-dashed border-line-strong p-3.5 text-sm text-faint">{text}</p>;
}

interface GroupColumnProps {
  group: Group;
  candidates: Candidate[];
  emptyText: string;
  onOpen: (resumeId: number) => void;
}

export function GroupColumn({ group, candidates, emptyText, onOpen }: GroupColumnProps) {
  const headingId = useId();
  const { title, explain, border, head } = GROUPS[group];
  return (
    <section aria-labelledby={headingId} className="overflow-hidden rounded-[18px] bg-surface px-3 pb-3.5">
      <div className={`-mx-3 mb-3 border-t-6 px-4 pt-3.5 pb-2.5 ${border} ${head}`}>
        <div className="flex items-center justify-between gap-2.5">
          <h2 id={headingId} className="text-base font-semibold">
            {title}
          </h2>
          <span className="text-[13px] text-muted tabular-nums">{candidates.length}</span>
        </div>
        <p className="mt-0.5 min-h-[39px] text-[13px] text-muted">{explain}</p>
      </div>
      <div className="flex flex-col gap-2">
        {candidates.length === 0 && <EmptyList text={emptyText} />}
        {candidates.map((candidate) => (
          <CandidateCard
            key={candidate.resume_id}
            candidate={candidate}
            className="border-transparent bg-bg"
            onOpen={onOpen}
          />
        ))}
      </div>
    </section>
  );
}
