import { useParams } from "react-router";
import type { ApiError } from "@/api/errors";
import { useEvaluationStatus, useRequirements, useResults, useVacancy } from "@/api/queries";
import type { EvaluationStatus, Group, Requirements, Results } from "@/api/types";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { RetryNotice } from "@/components/LoadError";
import { Notice } from "@/components/Notice";
import { Spinner } from "@/components/Spinner";
import { Button } from "@/components/ui/button";
import { plural } from "@/lib/format";
import { useLoaded } from "@/session/useLoaded";
import { CandidateCard } from "./CandidateCard";
import { CandidatePanel } from "./CandidatePanel";
import { ProgressBox, WaitingBox } from "./EvaluationBox";
import { EmptyList, GROUPS, GroupColumn } from "./GroupColumn";
import { useResultsDownload } from "./results-file";
import { useEvaluation } from "./useEvaluation";
import { usePanel } from "./usePanel";

interface ContentProps {
  sessionId: string;
  results: Results;
  requirements: Requirements;
  status: EvaluationStatus;
  /** Why the last request for the status failed. */
  statusError: ApiError | null;
}

function Heading({ sessionId, canRestart }: { sessionId: string; canRestart: boolean }) {
  const { session } = useLoaded();
  const vacancy = useVacancy(sessionId, session.has_vacancy);
  const { restart } = useEvaluation(sessionId);
  return (
    <div className="mb-5.5 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-[32px] leading-tight font-bold tracking-tight wrap-anywhere">
          {vacancy.data?.name || "Results"}
        </h1>
        <p className="mt-1.5 text-muted">Scores help you compare candidates. The decision is yours.</p>
      </div>
      {canRestart && (
        <Button variant="outline" className={NEUTRAL_BUTTON} onClick={restart}>
          Re-evaluate all
        </Button>
      )}
    </div>
  );
}

type CandidatesProps = Omit<ContentProps, "sessionId" | "statusError"> & { onOpen: (resumeId: number) => void };

/** A column per group; without a critical requirement the groups say nothing, so one list by score. */
function Candidates({ results, requirements, status, onOpen }: CandidatesProps) {
  const hasCritical = requirements.items.some((item) => item.included && item.category === "critical");

  if (hasCritical) {
    return (
      <div className="grid grid-cols-1 items-start gap-[18px] md:grid-cols-3">
        {(Object.keys(GROUPS) as Group[]).map((group) => (
          <GroupColumn
            key={group}
            group={group}
            candidates={results.evaluated.filter((candidate) => candidate.group === group)}
            emptyText={status.running ? "Waiting for results" : "No candidates"}
            onOpen={onOpen}
          />
        ))}
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-[760px]">
      <Notice>There are no critical requirements, so candidates are ranked by score only.</Notice>
      <div className="flex flex-col gap-2">
        {results.evaluated.length === 0 && <EmptyList text="No results yet" />}
        {results.evaluated.map((candidate) => (
          <CandidateCard
            key={candidate.resume_id}
            candidate={candidate}
            className="border-line bg-surface"
            onOpen={onOpen}
          />
        ))}
      </div>
    </div>
  );
}

function DownloadBar({ sessionId }: { sessionId: string }) {
  const { config } = useLoaded();
  const { available, download } = useResultsDownload(sessionId);
  return (
    <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-5">
      <p className="text-[13px] text-muted">
        Results are kept for {plural(config.session_ttl_seconds / 3_600, "hour")} after your last activity. Download
        them to keep a copy.
      </p>
      <Button className="ml-auto h-11 rounded-xl px-6 text-[15px]" disabled={!available} onClick={download}>
        Download CSV
      </Button>
    </div>
  );
}

function Progress({ status, statusError }: Pick<ContentProps, "status" | "statusError">) {
  // A session that is gone has its own dialog.
  const problem = statusError?.code === "session_not_found" ? null : statusError;
  return (
    <>
      {problem && <Notice tone="bad">{problem.message} The progress may be out of date.</Notice>}
      <ProgressBox status={status} stalled={problem !== null} />
    </>
  );
}

function Content({ sessionId, results, requirements, status, statusError }: ContentProps) {
  const { start } = useEvaluation(sessionId);
  const waiting = results.not_evaluated;
  const panel = usePanel((id) => {
    const found = [...results.evaluated, ...waiting].find((resume) => resume.resume_id === id);
    return found && { id, filename: found.filename, shortened: found.shortened };
  });
  return (
    <>
      <Heading sessionId={sessionId} canRestart={!status.running && results.evaluated.length > 0} />
      {status.running && <Progress status={status} statusError={statusError} />}
      {!status.running && waiting.length > 0 && <WaitingBox resumes={waiting} onEvaluate={start} />}
      <Candidates
        results={results}
        requirements={requirements}
        status={status}
        onOpen={(id) => panel.open(id, "evaluation")}
      />
      <DownloadBar sessionId={sessionId} />
      {panel.shown && (
        <CandidatePanel key={panel.shown.resume.id} sessionId={sessionId} onClose={panel.close} {...panel.shown} />
      )}
    </>
  );
}

/** The last step; see docs/specs/resume-screening-prototype/ui.md section 11.9. */
export function ResultsPage() {
  const { sessionId } = useParams() as { sessionId: string };
  const results = useResults(sessionId);
  const requirements = useRequirements(sessionId);
  const status = useEvaluationStatus(sessionId);

  if (results.data && requirements.data && status.data) {
    const data = { results: results.data, requirements: requirements.data, status: status.data };
    return <Content sessionId={sessionId} statusError={status.error} {...data} />;
  }
  const queries = [results, requirements, status];
  const error = queries.find((query) => query.error)?.error;
  if (!error || queries.some((query) => query.isFetching)) return <Spinner />;
  return <RetryNotice error={error} onRetry={() => Promise.all(queries.map((query) => query.refetch()))} />;
}
