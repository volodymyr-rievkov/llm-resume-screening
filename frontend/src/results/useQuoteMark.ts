import { useCallback, useRef, useState } from "react";
import type { QuoteLocation } from "@/api/types";

/** The marked quote of the resume text. `reveal` moves to it once after each `show`, when it is on the page. */
export function useQuoteMark() {
  const [mark, setMark] = useState<QuoteLocation>();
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
    show: (place: QuoteLocation) => {
      due.current = true;
      setMark(place);
    },
    /** For when the reader goes elsewhere before the text has come. */
    cancel: () => {
      due.current = false;
    },
  };
}
