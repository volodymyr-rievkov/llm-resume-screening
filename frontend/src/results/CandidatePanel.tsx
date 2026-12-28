import { X } from "lucide-react";
import { useState } from "react";
import { useQuoteLocations, useResults } from "@/api/queries";
import type { Candidate, QuoteLocation } from "@/api/types";
import { RetryNotice } from "@/components/LoadError";
import { ScoreRing } from "@/components/ScoreRing";
import { Button } from "@/components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EvaluationTab } from "./EvaluationTab";
import { GROUPS } from "./GroupColumn";
import { ResumeTextTab } from "./ResumeTextTab";
import type { PanelResume, PanelTab } from "./usePanel";
import { useQuoteMark } from "./useQuoteMark";

function PanelHeader({ filename, candidate }: { filename: string; candidate?: Candidate }) {
  return (
    <div className="flex items-center gap-4 px-6 pt-5">
      {candidate && <ScoreRing score={candidate.score} size="large" />}
      <div className="min-w-0 flex-1">
        <SheetTitle className="truncate text-[19px] font-semibold" title={filename}>
          {filename}
        </SheetTitle>
        {candidate && (
          <p className="text-muted tabular-nums">
            Score {candidate.score.toFixed(2)}, rank {candidate.rank}, {GROUPS[candidate.group].title.toLowerCase()}
          </p>
        )}
      </div>
      <SheetClose render={<Button variant="ghost" size="icon" aria-label="Close" title="Close" />}>
        <X aria-hidden="true" />
      </SheetClose>
    </div>
  );
}

const TAB = "flex-none px-0 text-sm after:bg-accent data-active:font-semibold";
const BODY = "min-h-0 overflow-y-auto scroll-smooth px-6 pt-5 pb-10 motion-reduce:scroll-auto";

interface CandidatePanelProps {
  sessionId: string;
  resume: PanelResume;
  initialTab: PanelTab;
  onClose: () => void;
}

/** The side panel of a resume; see specs/resume-screening-prototype/ui.md section 11.9. */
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
  const showInResume = (place: QuoteLocation) => {
    show(place);
    setChosen("text");
  };

  return (
    <Sheet open onOpenChange={onClose}>
      <SheetContent
        showCloseButton={false}
        className="gap-0 text-[15px] data-[side=right]:w-[min(620px,94vw)] data-[side=right]:sm:max-w-[620px]"
      >
        <PanelHeader filename={resume.filename} candidate={candidate} />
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
            <TabsContent value="evaluation" className={tab === "evaluation" ? BODY : `${BODY} hidden`} keepMounted>
              <EvaluationTab candidate={candidate} places={places} onShow={showInResume} />
            </TabsContent>
          )}
          <TabsContent value="text" className={BODY}>
            {!candidate && results.error && (
              <div className="mb-4">
                <RetryNotice error={results.error} onRetry={() => results.refetch()} />
              </div>
            )}
            <ResumeTextTab sessionId={sessionId} resume={resume} mark={mark} markRef={reveal} />
          </TabsContent>
        </Tabs>
      </SheetContent>
    </Sheet>
  );
}
