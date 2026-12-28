import type { Ref } from "react";
import { useResumeText } from "@/api/queries";
import type { QuoteLocation } from "@/api/types";
import { RetryNotice } from "@/components/LoadError";
import { Spinner } from "@/components/Spinner";
import { formatNumber } from "@/lib/format";
import { useLoaded } from "@/session/useLoaded";
import type { PanelResume } from "./usePanel";

/** The text with one place marked. The offsets count code points, not string indexes. */
function Marked({ text, place, markRef }: { text: string; place: QuoteLocation; markRef: Ref<HTMLElement> }) {
  const points = Array.from(text);
  const part = (start: number, end?: number) => points.slice(start, end).join("");
  return (
    <>
      {part(0, place.start)}
      <mark ref={markRef} tabIndex={-1} className="rounded-[2px] bg-accent-soft text-inherit">
        {part(place.start, place.end)}
      </mark>
      {part(place.end)}
    </>
  );
}

interface ResumeTextTabProps {
  sessionId: string;
  resume: PanelResume;
  mark?: QuoteLocation;
  markRef: Ref<HTMLElement>;
}

/** The text the model gets, with its line breaks. */
export function ResumeTextTab({ sessionId, resume, mark, markRef }: ResumeTextTabProps) {
  const { config } = useLoaded();
  const { data, error, isFetching, refetch } = useResumeText(sessionId, resume.id);

  const body = () => {
    if (data) {
      return (
        <div data-testid="resume-text" className="text-sm whitespace-pre-wrap wrap-anywhere">
          {mark ? <Marked text={data.text} place={mark} markRef={markRef} /> : data.text}
        </div>
      );
    }
    if (!error || isFetching) return <Spinner />;
    return <RetryNotice error={error} onRetry={() => refetch()} />;
  };

  return (
    <>
      <p className="mb-3.5 text-[13px] text-muted">
        This exact text is sent to the model.
        {resume.shortened &&
          ` The file was longer, so only the first ${formatNumber(config.max_text_chars)} characters are used.`}
      </p>
      {body()}
    </>
  );
}
