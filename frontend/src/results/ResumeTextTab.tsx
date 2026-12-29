import type { Ref } from "react";
import { useResumeText } from "@/api/queries";
import type { QuotePlace } from "@/api/types";
import { RetryNotice } from "@/components/LoadError";
import { MarkedText } from "@/components/MarkedText";
import { Spinner } from "@/components/Spinner";
import { formatNumber } from "@/lib/format";
import { useLoaded } from "@/session/useLoaded";
import type { PanelResume } from "./usePanel";

interface ResumeTextTabProps {
  sessionId: string;
  resume: PanelResume;
  mark?: QuotePlace;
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
          <MarkedText text={data.text} mark={mark} markRef={markRef} />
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
