import { beforeEach } from "vitest";
import type { QuotePlace } from "@/api/types";

/** Where a quote is in a text, in code points, as the server counts them. */
export function placeOf(quote: string, source: string): QuotePlace {
  const start = Array.from(source.slice(0, source.indexOf(quote))).length;
  return { start, end: start + Array.from(quote).length };
}

/** The elements that were scrolled to in the current test; jsdom cannot scroll. */
export function recordScrolls() {
  const scrolled: Element[] = [];
  beforeEach(() => {
    scrolled.length = 0;
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this);
    };
  });
  return scrolled;
}
