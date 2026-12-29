import type { Ref, RefObject } from "react";
import { useVacancy } from "@/api/queries";
import type { QuotePlace } from "@/api/types";
import { RetryNotice } from "@/components/LoadError";
import { MarkedText } from "@/components/MarkedText";
import { PANEL_BODY, SidePanel } from "@/components/SidePanel";
import { Spinner } from "@/components/Spinner";

interface VacancyPanelProps {
  sessionId: string;
  mark?: QuotePlace;
  markRef: Ref<HTMLElement>;
  /** What gets the focus back. */
  opener: RefObject<HTMLElement | null>;
  onClose: () => void;
}

/** The stored vacancy, never the draft: the quotes come from it. See ui.md section 11.6. */
export function VacancyPanel({ sessionId, mark, markRef, opener, onClose }: VacancyPanelProps) {
  const { data, error, isFetching, refetch } = useVacancy(sessionId, true);

  const body = () => {
    if (data) {
      return (
        <div data-testid="vacancy-text" className="text-sm whitespace-pre-wrap wrap-anywhere">
          <MarkedText text={data.text} mark={mark} markRef={markRef} />
        </div>
      );
    }
    if (!error || isFetching) return <Spinner />;
    return <RetryNotice error={error} onRetry={() => refetch()} />;
  };

  return (
    // A mark takes the focus itself, maybe before the dialog can see where the focus was.
    <SidePanel title={data?.name || "Vacancy"} initialFocus={!mark} finalFocus={opener} onClose={onClose}>
      <div className={`mt-3.5 border-t border-line ${PANEL_BODY}`}>
        <p className="mb-3.5 text-[13px] text-muted">The requirements were extracted from this text.</p>
        {body()}
      </div>
    </SidePanel>
  );
}
