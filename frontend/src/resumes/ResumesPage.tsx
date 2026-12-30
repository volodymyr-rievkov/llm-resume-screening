import { flushSync } from "react-dom";
import { useParams } from "react-router";
import { useResumes } from "@/api/queries";
import type { Config, Resume } from "@/api/types";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { RetryNotice } from "@/components/LoadError";
import { Notice } from "@/components/Notice";
import { Spinner } from "@/components/Spinner";
import { Button } from "@/components/ui/button";
import { formatNumber, plural } from "@/lib/format";
import { nextFocus } from "@/lib/next-focus";
import { CandidatePanel } from "@/results/CandidatePanel";
import { usePanel } from "@/results/usePanel";
import { useLoaded } from "@/session/useLoaded";
import { DropZone } from "./DropZone";
import { EvaluationButtons } from "./EvaluationButtons";
import { LocalRow, ResumeRow } from "./FileRow";
import { useRemoveResume } from "./useRemoveResume";
import { type TooLongFile, useUpload } from "./useUpload";

/** Runs an action that takes its own button off the screen, then moves the focus on. */
function moveOn(act: () => void) {
  const focusNext = nextFocus(document.activeElement as Element);
  flushSync(act);
  focusNext();
}

interface TooLongNoticeProps {
  files: TooLongFile[];
  config: Config;
  onShorten: (files: TooLongFile[]) => void;
}

function TooLongNotice({ files, config, onShorten }: TooLongNoticeProps) {
  return (
    <div className="mt-4.5">
      <Notice
        action={
          files.length > 1 && (
            <Button variant="outline" className={NEUTRAL_BUTTON} onClick={() => onShorten(files)}>
              Shorten all
            </Button>
          )
        }
      >
        {plural(files.length, "resume")} over the {formatNumber(config.max_text_chars)} character limit. Shortening
        removes the end of the text, so anything written there will not be counted.
      </Notice>
    </div>
  );
}

interface ResumeListProps {
  sessionId: string;
  resumes: Resume[];
  upload: ReturnType<typeof useUpload>;
  onOpen: (resumeId: number) => void;
}

/** The files of this browser first, then the resumes of the session. */
function ResumeList({ sessionId, resumes, upload, onOpen }: ResumeListProps) {
  const { config } = useLoaded();
  const remove = useRemoveResume(sessionId);
  if (upload.files.length + resumes.length === 0) return null;

  return (
    <section className="mt-6.5">
      <div className="flex items-center justify-between gap-2.5">
        <h2 className="text-lg font-semibold">Resumes</h2>
        <span className="text-[13px] text-muted tabular-nums">
          {formatNumber(resumes.length)} of {formatNumber(config.max_resumes_per_session)}
        </span>
      </div>
      <ul aria-label="Resumes" className="mt-2.5 rounded-xl border border-line bg-surface">
        {upload.files.map((file) => (
          <LocalRow
            key={file.key}
            file={file}
            onShorten={(one) => moveOn(() => upload.shorten([one]))}
            onDismiss={(key) => moveOn(() => upload.dismiss(key))}
          />
        ))}
        {resumes.map((resume) => (
          <ResumeRow
            key={resume.id}
            resume={resume}
            maxChars={config.max_text_chars}
            onRemove={remove}
            onOpen={onOpen}
          />
        ))}
      </ul>
    </section>
  );
}

function Resumes({ sessionId }: { sessionId: string }) {
  const { config } = useLoaded();
  const resumes = useResumes(sessionId);
  const upload = useUpload(sessionId);
  const tooLong = upload.files.filter((file) => file.state === "too_long");
  const shortenAll = (files: TooLongFile[]) => moveOn(() => upload.shorten(files));
  const panel = usePanel((id) => resumes.data?.find((resume) => resume.id === id));

  const list = () => {
    if (resumes.data) {
      const open = (id: number) => panel.open(id, "text");
      return <ResumeList sessionId={sessionId} resumes={resumes.data} upload={upload} onOpen={open} />;
    }
    if (!resumes.error || resumes.isFetching) return <Spinner />;
    return (
      <div className="mt-4.5">
        <RetryNotice error={resumes.error} onRetry={() => resumes.refetch()} />
      </div>
    );
  };

  return (
    <>
      <DropZone config={config} onFiles={upload.add} />
      {tooLong.length > 0 && <TooLongNotice files={tooLong} config={config} onShorten={shortenAll} />}
      {list()}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
        <span role="status" className="text-sm text-muted">
          {tooLong.length > 0 && `${plural(tooLong.length, "resume")} will be skipped until you decide.`}
        </span>
        <span className="ml-auto flex flex-wrap gap-2.5">
          {resumes.data && <EvaluationButtons sessionId={sessionId} resumes={resumes.data} />}
        </span>
      </div>
      {panel.shown && (
        <CandidatePanel key={panel.shown.resume.id} sessionId={sessionId} onClose={panel.close} {...panel.shown} />
      )}
    </>
  );
}

/** The third step; see docs/specs/resume-screening-prototype/ui.md section 11.7. */
export function ResumesPage() {
  const { sessionId } = useParams() as { sessionId: string };
  return (
    <div className="mx-auto max-w-[760px]">
      <div className="mb-5.5">
        <h1 className="text-[32px] leading-tight font-bold tracking-tight">Add resumes</h1>
        <p className="mt-1.5 max-w-[65ch] text-muted">
          Drop several files at once. You can add more later, only new ones will be evaluated.
        </p>
      </div>
      <Resumes sessionId={sessionId} />
    </div>
  );
}
