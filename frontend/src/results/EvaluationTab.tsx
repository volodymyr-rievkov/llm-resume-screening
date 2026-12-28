import { useId, useState } from "react";
import type { Candidate, RatingView } from "@/api/types";
import { RatingBars, ratingOf } from "@/components/RatingBars";
import { Tag } from "@/components/Tag";
import { CATEGORIES } from "@/requirements/board";
import { columnTitle } from "@/requirements/Column";

interface RatingItemProps {
  id: string;
  rating: RatingView;
  highlighted: boolean;
}

function RatingItem({ id, rating, highlighted }: RatingItemProps) {
  const { label, tone } = ratingOf(rating.rating);
  return (
    <li
      id={id}
      aria-labelledby={`${id}-name`}
      aria-current={highlighted || undefined}
      className={`border-t border-line px-2 py-3.5 first:border-t-0 ${highlighted ? "rounded-md bg-accent-soft" : ""}`}
    >
      <div className="flex items-start justify-between gap-2.5">
        <b id={`${id}-name`} className="min-w-0 font-semibold wrap-anywhere">
          {rating.requirement_text}
        </b>
        <span className="flex-none">
          <Tag tone={tone}>{label}</Tag>
        </span>
      </div>
      <p className="text-muted wrap-anywhere">{rating.explanation}</p>
      {rating.quote && (
        <blockquote className="mt-2 rounded-md bg-bg px-3 py-2 wrap-anywhere">"{rating.quote}"</blockquote>
      )}
      {!rating.evidence_confirmed && (
        <p className="mt-2">
          <Tag tone="warn">This quote was not found in the resume</Tag>
        </p>
      )}
    </li>
  );
}

/** The ratings of a candidate by category; a segment of the bars leads to its requirement. */
export function EvaluationTab({ candidate: { ratings, model } }: { candidate: Candidate }) {
  const prefix = useId();
  const [selected, setSelected] = useState<number>();
  const itemId = (requirementId: number) => `${prefix}-${requirementId}`;
  const select = (requirementId: number) => {
    setSelected(requirementId);
    (document.getElementById(itemId(requirementId)) as HTMLElement).scrollIntoView({ block: "center" });
  };

  return (
    <>
      <RatingBars ratings={ratings} categories={CATEGORIES} size="large" onSelect={select} />
      {CATEGORIES.map((category) => {
        const own = ratings.filter((rating) => rating.category === category);
        if (own.length === 0) return null;
        return (
          <section key={category} className="mt-5.5">
            <h3 className="px-2 text-sm font-semibold text-muted">{columnTitle(category)}</h3>
            <ul>
              {own.map((rating) => (
                <RatingItem
                  key={rating.requirement_id}
                  id={itemId(rating.requirement_id)}
                  rating={rating}
                  highlighted={rating.requirement_id === selected}
                />
              ))}
            </ul>
          </section>
        );
      })}
      <p className="mt-5 text-[13px] text-muted">Evaluated by {model}</p>
    </>
  );
}
