import type { Ref } from "react";
import type { QuotePlace } from "@/api/types";

interface MarkedTextProps {
  text: string;
  mark?: QuotePlace;
  markRef: Ref<HTMLElement>;
}

/** A text with at most one place marked. The offsets count code points, not string indexes. */
export function MarkedText({ text, mark, markRef }: MarkedTextProps) {
  if (!mark) return text;
  const points = Array.from(text);
  const part = (start: number, end?: number) => points.slice(start, end).join("");
  return (
    <>
      {part(0, mark.start)}
      <mark ref={markRef} tabIndex={-1} className="rounded-[2px] bg-accent-soft text-inherit">
        {part(mark.start, mark.end)}
      </mark>
      {part(mark.end)}
    </>
  );
}
