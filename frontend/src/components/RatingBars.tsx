import type { Category, RatingView } from "@/api/types";
import { columnTitle } from "@/requirements/Column";

/** What a rating is called, its tag and how its segment looks, by its value. */
const RATINGS = [
  { label: "Not found", tone: "bad", segment: "border-bad" },
  {
    label: "Partly met",
    tone: "warn",
    segment: "border-warn-mark bg-[linear-gradient(90deg,var(--color-warn-mark)_50%,var(--color-surface)_50%)]",
  },
  { label: "Met", tone: "good", segment: "border-good bg-good" },
] as const;

export const ratingOf = (value: number) => RATINGS[value] as (typeof RATINGS)[number];

const SIZES = {
  small: { grid: "gap-x-2.5 gap-y-1.5 text-xs", segment: "h-2 max-w-11 rounded-[2px]" },
  large: { grid: "gap-x-3.5 gap-y-2.5 text-sm", segment: "h-4.5 rounded-[4px]" },
};

interface RatingBarsProps {
  ratings: RatingView[];
  categories: readonly Category[];
  size: keyof typeof SIZES;
  /** With it each segment is a button. */
  onSelect?: (requirementId: number) => void;
}

type SegmentProps = Pick<RatingBarsProps, "size" | "onSelect"> & { rating: RatingView };

function Segment({ rating, size, onSelect }: SegmentProps) {
  const { label, segment } = ratingOf(rating.rating);
  const title = `${rating.requirement_text}: ${label}`;
  const look = `flex-1 border ${SIZES[size].segment} ${segment}`;
  if (!onSelect) return <span className={look} title={title} />;
  return (
    <button
      type="button"
      className={`${look} hover:brightness-90`}
      title={title}
      aria-label={title}
      onClick={() => onSelect(rating.requirement_id)}
    />
  );
}

function Legend() {
  return (
    <ul aria-label="Legend" className="mt-3.5 flex flex-wrap gap-4.5 text-[13px] text-muted">
      {RATINGS.toReversed().map(({ label, segment }) => (
        <li key={label} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={`h-2.5 w-4.5 rounded-[2px] border ${segment}`} />
          {label}
        </li>
      ))}
    </ul>
  );
}

/** A row per category that has ratings, the met requirements first. */
export function RatingBars({ ratings, categories, size, onSelect }: RatingBarsProps) {
  return (
    <>
      <span className={`grid grid-cols-[auto_minmax(0,1fr)_auto] items-center text-muted ${SIZES[size].grid}`}>
        {categories.map((category) => {
          const row = ratings.filter((rating) => rating.category === category).sort((a, b) => b.rating - a.rating);
          if (row.length === 0) return null;
          return (
            <span key={category} className="contents">
              <span>{columnTitle(category)}</span>
              <span className="flex gap-0.5">
                {row.map((rating) => (
                  <Segment key={rating.requirement_id} rating={rating} size={size} onSelect={onSelect} />
                ))}
              </span>
              <span className="text-right tabular-nums">
                {row.filter((rating) => rating.rating === 2).length} of {row.length}
              </span>
            </span>
          );
        })}
      </span>
      {size === "large" && <Legend />}
    </>
  );
}
