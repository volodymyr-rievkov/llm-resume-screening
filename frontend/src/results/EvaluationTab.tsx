import { useId, useState } from "react";
import type { Candidate, QuoteLocation, RatingView } from "@/api/types";
import { RatingBars, ratingOf } from "@/components/RatingBars";
import { Tag } from "@/components/Tag";
import { CATEGORIES } from "@/requirements/board";
import { columnTitle } from "@/requirements/Column";

interface RatingItemProps {
  id: string;
  rating: RatingView;
  highlighted: boolean;
  /** Where the quote is in the resume, when that is known. */
  place?: QuoteLocation;
  onShow: (place: QuoteLocation) => void;
}

function Quote({ text, place, onShow }: Pick<RatingItemProps, "place" | "onShow"> & { text: string }) {
  const quoted = `"${text}"`;
  const look = "block w-full rounded-md bg-bg px-3 py-2 wrap-anywhere";
  return (
    <blockquote className="mt-2">
      {place ? (
        <button
          type="button"
          className={`${look} cursor-pointer text-left hover:bg-accent-soft`}
          title="Show in the resume"
          onClick={() => onShow(place)}
        >
          {quoted}
        </button>
      ) : (
        <span className={look}>{quoted}</span>
      )}
    </blockquote>
  );
}

function RatingItem({ id, rating, highlighted, place, onShow }: RatingItemProps) {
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
      {rating.quote && <Quote text={rating.quote} place={place} onShow={onShow} />}
      {!rating.evidence_confirmed && (
        <p className="mt-2">
          <Tag tone="warn">This quote was not found in the resume</Tag>
        </p>
      )}
    </li>
  );
}

interface EvaluationTabProps {
  candidate: Candidate;
  places?: QuoteLocation[];
  onShow: (place: QuoteLocation) => void;
}

/** The ratings of a candidate by category; a segment of the bars leads to its requirement. */
export function EvaluationTab({ candidate: { ratings, model }, places, onShow }: EvaluationTabProps) {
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
                  place={places?.find((place) => place.requirement_id === rating.requirement_id)}
                  onShow={onShow}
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
