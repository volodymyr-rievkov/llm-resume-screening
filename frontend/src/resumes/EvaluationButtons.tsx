import { useNavigate } from "react-router";
import { useEvaluationStatus } from "@/api/queries";
import type { Resume } from "@/api/types";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { Button } from "@/components/ui/button";
import { plural } from "@/lib/format";
import { useEvaluation } from "@/results/useEvaluation";

const BIG = "h-11 rounded-xl px-6 text-[15px]";

/** What the resumes and the running evaluation allow to do next. */
export function EvaluationButtons({ sessionId, resumes }: { sessionId: string; resumes: Resume[] }) {
  const running = useEvaluationStatus(sessionId).data?.running;
  const evaluation = useEvaluation(sessionId);
  const navigate = useNavigate();
  const toResults = () => navigate(`/s/${sessionId}/results`);
  const waiting = resumes.filter((resume) => resume.status !== "done").length;

  if (running) {
    return (
      <Button className={BIG} onClick={toResults}>
        See progress
      </Button>
    );
  }
  const evaluate = (
    <Button className={BIG} disabled={resumes.length === 0} onClick={evaluation.start}>
      {resumes.length === 0 ? "Evaluate resumes" : `Evaluate ${plural(waiting, "resume")}`}
    </Button>
  );
  if (waiting === resumes.length) return evaluate;

  const again = (
    <Button variant="outline" className={`${BIG} ${NEUTRAL_BUTTON}`} onClick={evaluation.restart}>
      Re-evaluate all
    </Button>
  );
  if (waiting > 0) {
    return (
      <>
        <Button variant="outline" className={`${BIG} ${NEUTRAL_BUTTON}`} onClick={toResults}>
          To results
        </Button>
        {again}
        {evaluate}
      </>
    );
  }
  return (
    <>
      {again}
      <Button className={BIG} onClick={toResults}>
        To results
      </Button>
    </>
  );
}
