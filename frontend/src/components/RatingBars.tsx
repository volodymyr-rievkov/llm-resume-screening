import type { Category, RatingView } from "@/api/types";
import { columnTitle } from "@/requirements/Column";

/** What a rating is called and how its segment looks, by its value. */
export const RATINGS = [
  { label: "Not found", segment: "border-bad" },
  {
    label: "Partly met",
    segment: "border-warn-mark bg-[linear-gradient(90deg,var(--color-warn-mark)_50%,var(--color-surface)_50%)]",
  },
  { label: "Met", segment: "border-good bg-good" },
] as const;

export const ratingOf = (value: number) => RATINGS[value] as (typeof RATINGS)[number];

interface RatingBarsProps {
  ratings: RatingView[];
  categories: readonly Category[];
  size: "small";
}

function Segment({ rating }: { rating: RatingView }) {
  const { label, segment } = ratingOf(rating.rating);
  return (
    <span
      className={`h-2 max-w-11 flex-1 rounded-[2px] border ${segment}`}
      title={`${rating.requirement_text}: ${label}`}
    />
  );
}

/** A row per category that has ratings, the met requirements first. */
export function RatingBars({ ratings, categories }: RatingBarsProps) {
  return (
    <span className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2.5 gap-y-1.5 text-xs text-muted">
      {categories.map((category) => {
        const row = ratings.filter((rating) => rating.category === category).sort((a, b) => b.rating - a.rating);
        if (row.length === 0) return null;
        return (
          <span key={category} className="contents">
            <span>{columnTitle(category)}</span>
            <span className="flex gap-0.5">
              {row.map((rating) => (
                <Segment key={rating.requirement_id} rating={rating} />
              ))}
            </span>
            <span className="text-right tabular-nums">
              {row.filter((rating) => rating.rating === 2).length} of {row.length}
            </span>
          </span>
        );
      })}
    </span>
  );
}
