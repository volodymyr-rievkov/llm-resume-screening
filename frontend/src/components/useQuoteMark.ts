import { useCallback, useRef, useState } from "react";
import type { QuotePlace } from "@/api/types";

/** The marked quote of a text. `reveal` moves to it once after each `show`, when it is on the page. */
export function useQuoteMark() {
  const [mark, setMark] = useState<QuotePlace>();
  const due = useRef(false);
  const reveal = useCallback((element: HTMLElement | null) => {
    if (!element || !due.current) return;
    due.current = false;
    element.scrollIntoView({ block: "center" });
    element.focus({ preventScroll: true });
  }, []);

  return {
    mark,
    reveal,
    /** Without a place, the text has no mark. */
    show: (place?: QuotePlace) => {
      due.current = !!place;
      setMark(place);
    },
    /** For when the reader goes elsewhere before the text has come. */
    cancel: () => {
      due.current = false;
    },
  };
}
