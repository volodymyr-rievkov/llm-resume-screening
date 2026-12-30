import { useParams } from "react-router";
import { VacancyStep } from "./VacancyStep";

/** The first step; see docs/specs/resume-screening-prototype/ui.md section 11.5. */
export function VacancyPage() {
  const { sessionId } = useParams() as { sessionId: string };
  return (
    <div className="mx-auto max-w-[760px]">
      <div className="mb-5.5">
        <h1 className="text-[32px] leading-tight font-bold tracking-tight">Start with the vacancy</h1>
        <p className="mt-1.5 max-w-[65ch] text-muted">
          Paste the text or drop a file here. The model will turn it into a list of requirements you can edit.
        </p>
      </div>
      <VacancyStep sessionId={sessionId} />
    </div>
  );
}
