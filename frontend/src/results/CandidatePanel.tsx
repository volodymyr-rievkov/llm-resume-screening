import { useState } from "react";
import { useQuoteLocations, useResults } from "@/api/queries";
import type { QuotePlace } from "@/api/types";
import { RetryNotice } from "@/components/LoadError";
import { ScoreRing } from "@/components/ScoreRing";
import { PANEL_BODY, SidePanel } from "@/components/SidePanel";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useQuoteMark } from "@/components/useQuoteMark";
import { EvaluationTab } from "./EvaluationTab";
import { GROUPS } from "./GroupColumn";
import { ResumeTextTab } from "./ResumeTextTab";
import type { PanelResume, PanelTab } from "./usePanel";

const TAB = "flex-none px-0 text-sm after:bg-accent data-active:font-semibold";

interface CandidatePanelProps {
  sessionId: string;
  resume: PanelResume;
  initialTab: PanelTab;
  onClose: () => void;
}

/** The side panel of a resume; see docs/specs/resume-screening-prototype/ui.md section 11.9. */
export function CandidatePanel({ sessionId, resume, initialTab, onClose }: CandidatePanelProps) {
  const results = useResults(sessionId);
  const candidate = results.data?.evaluated.find((one) => one.resume_id === resume.id);
  const [chosen, setChosen] = useState(initialTab);
  const tab: PanelTab = candidate ? chosen : "text";
  const places = useQuoteLocations(sessionId, resume.id, !!candidate).data;
  const { mark, reveal, show, cancel } = useQuoteMark();
  const choose = (next: PanelTab) => {
    cancel();
    setChosen(next);
  };
  const showInResume = (place: QuotePlace) => {
    show(place);
    setChosen("text");
  };

  return (
    <SidePanel
      title={resume.filename}
      before={candidate && <ScoreRing score={candidate.score} size="large" />}
      details={
        candidate &&
        `Score ${candidate.score.toFixed(2)}, rank ${candidate.rank}, ${GROUPS[candidate.group].title.toLowerCase()}`
      }
      onClose={onClose}
    >
      <Tabs value={tab} onValueChange={choose} className="min-h-0 flex-1 gap-0">
        <TabsList variant="line" className="mt-3.5 w-full justify-start gap-5 border-b border-line px-6">
          {candidate && (
            <TabsTrigger value="evaluation" className={TAB}>
              Evaluation
            </TabsTrigger>
          )}
          <TabsTrigger value="text" className={TAB}>
            Resume text
          </TabsTrigger>
        </TabsList>
        {/* Kept mounted: the way back from a quote finds the same scroll position. Hidden here too, because the
            library does it a commit later, after a marked place has already been moved to. */}
        {candidate && (
          <TabsContent
            value="evaluation"
            className={tab === "evaluation" ? PANEL_BODY : `${PANEL_BODY} hidden`}
            keepMounted
          >
            <EvaluationTab candidate={candidate} places={places} onShow={showInResume} />
          </TabsContent>
        )}
        <TabsContent value="text" className={PANEL_BODY}>
          {!candidate && results.error && (
            <div className="mb-4">
              <RetryNotice error={results.error} onRetry={() => results.refetch()} />
            </div>
          )}
          <ResumeTextTab sessionId={sessionId} resume={resume} mark={mark} markRef={reveal} />
        </TabsContent>
      </Tabs>
    </SidePanel>
  );
}
