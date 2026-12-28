import type { Candidate } from "@/api/types";
import { RatingBars } from "@/components/RatingBars";
import { ScoreRing } from "@/components/ScoreRing";
import { Tag } from "@/components/Tag";
import { plural } from "@/lib/format";
import { CATEGORIES } from "@/requirements/board";

function CardTags({ candidate: { unconfirmed_count, shortened } }: { candidate: Candidate }) {
  if (unconfirmed_count === 0 && !shortened) return null;
  return (
    <span className="col-start-2 col-end-4 mt-1.5 flex flex-wrap gap-1.5">
      {unconfirmed_count > 0 && <Tag tone="warn">{plural(unconfirmed_count, "quote")} not confirmed</Tag>}
      {shortened && <Tag tone="warn">Shortened</Tag>}
    </span>
  );
}

interface CandidateCardProps {
  candidate: Candidate;
  className: string;
  onOpen: (resumeId: number) => void;
}

/** An evaluated candidate; the rank is the server's and runs across the groups. */
export function CandidateCard({ candidate, className, onOpen }: CandidateCardProps) {
  return (
    <button
      type="button"
      onClick={() => onOpen(candidate.resume_id)}
      className={`grid w-full grid-cols-[26px_minmax(0,1fr)_auto] items-center gap-x-2 rounded-[14px] border px-3.5 py-3 text-left transition motion-safe:hover:-translate-y-0.5 hover:shadow-md ${className}`}
    >
      <span className="text-faint tabular-nums">{candidate.rank}</span>
      <span className="truncate font-semibold" title={candidate.filename}>
        {candidate.filename}
      </span>
      <ScoreRing score={candidate.score} size="small" />
      <span className="col-start-2 col-end-4 mt-1.5">
        <RatingBars ratings={candidate.ratings} categories={CATEGORIES} size="small" />
      </span>
      <CardTags candidate={candidate} />
    </button>
  );
}
