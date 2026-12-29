import { useId } from "react";

const SIZES = {
  small: "size-13 text-lg",
  large: "size-17 text-[22px]",
};

const circle = { cx: 20, cy: 20, r: 17, fill: "none", strokeWidth: 4 };

/** The score as a ring filled by that percent, with the whole number inside. */
export function ScoreRing({ score, size }: { score: number; size: keyof typeof SIZES }) {
  const gradient = useId();
  return (
    <span className={`relative grid flex-none place-items-center font-bold text-ink tabular-nums ${SIZES[size]}`}>
      <svg aria-hidden="true" viewBox="0 0 40 40" className="absolute inset-0 size-full -rotate-90">
        <linearGradient id={gradient} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" className="[stop-color:var(--color-ring-from)]" />
          <stop offset="1" className="[stop-color:var(--color-ring-to)]" />
        </linearGradient>
        <circle {...circle} className="stroke-line" />
        {score > 0 && (
          <circle
            {...circle}
            className="motion-safe:animate-arc"
            stroke={`url(#${gradient})`}
            strokeLinecap="round"
            pathLength={100}
            strokeDasharray={`${score} 100`}
          />
        )}
      </svg>
      <span className="relative">{Math.round(score)}</span>
    </span>
  );
}
