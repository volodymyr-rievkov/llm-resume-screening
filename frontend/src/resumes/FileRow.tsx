import { Loader2Icon, X } from "lucide-react";
import type { ReactNode } from "react";
import type { Resume, ResumeStatus } from "@/api/types";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { Tag } from "@/components/Tag";
import { Button } from "@/components/ui/button";
import { formatNumber, plural } from "@/lib/format";
import type { LocalFile } from "@/session/drafts";
import type { TooLongFile } from "./useUpload";

interface RowProps {
  name: string;
  faint?: boolean;
  /** With it the name is a button that opens the resume. */
  onOpen?: () => void;
  children: ReactNode;
}

function Name({ name, onOpen }: Pick<RowProps, "name" | "onOpen">) {
  if (!onOpen) return name;
  return (
    <button
      type="button"
      className="max-w-full truncate text-left align-bottom underline-offset-3 hover:text-accent-dark hover:underline"
      title="Show the text sent to the model"
      onClick={onOpen}
    >
      {name}
    </button>
  );
}

function Row({ name, faint, onOpen, children }: RowProps) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-line py-2 pr-2.5 pl-4 first:border-t-0">
      <span className={`min-w-40 flex-1 truncate ${faint ? "text-faint" : ""}`} title={onOpen ? undefined : name}>
        <Name name={name} onOpen={onOpen} />
      </span>
      <span className="ml-auto flex flex-wrap items-center justify-end gap-x-3 gap-y-1.5">{children}</span>
    </li>
  );
}

function CrossButton({ label, disabled, onClick }: { label: string; disabled?: boolean; onClick: () => void }) {
  return (
    <Button variant="ghost" size="icon" aria-label={label} title={label} disabled={disabled} onClick={onClick}>
      <X aria-hidden="true" />
    </Button>
  );
}

const spinner = <Loader2Icon aria-hidden="true" className="size-3 animate-spin" />;

interface LocalRowProps {
  file: LocalFile;
  onShorten: (file: TooLongFile) => void;
  onDismiss: (key: string) => void;
}

/** A file that is not a resume of the session. */
export function LocalRow({ file, onShorten, onDismiss }: LocalRowProps) {
  const dismiss = (label: string) => <CrossButton label={label} onClick={() => onDismiss(file.key)} />;

  if (file.state === "reading") {
    return (
      <Row name={file.name}>
        <Tag>
          {spinner}
          Reading
        </Tag>
      </Row>
    );
  }
  if (file.state === "too_long") {
    return (
      <Row name={file.name}>
        <Tag tone="warn">{plural(file.over, "character")} over</Tag>
        <Button variant="outline" size="sm" className={NEUTRAL_BUTTON} onClick={() => onShorten(file)}>
          Shorten
        </Button>
        {dismiss("Do not add")}
      </Row>
    );
  }
  return (
    <Row name={file.name} faint>
      {file.state === "duplicate" ? <Tag>Same text as {file.of}</Tag> : <Tag tone="bad">{file.reason}</Tag>}
      {dismiss("Dismiss")}
    </Row>
  );
}

const STATUS = {
  pending: { tone: "neutral", label: "Ready" },
  processing: { tone: "accent", label: "Evaluating" },
  done: { tone: "good", label: "Evaluated" },
  failed: { tone: "bad", label: "Evaluation failed" },
} as const satisfies Record<ResumeStatus, { tone: string; label: string }>;

interface ResumeRowProps {
  resume: Resume;
  maxChars: number;
  onRemove: (resume: Resume) => void;
  onOpen: (resumeId: number) => void;
}

export function ResumeRow({ resume, maxChars, onRemove, onOpen }: ResumeRowProps) {
  const { tone, label } = STATUS[resume.status];
  const processing = resume.status === "processing";

  return (
    <Row name={resume.filename} onOpen={() => onOpen(resume.id)}>
      {resume.shortened && <Tag tone="warn">Shortened to {formatNumber(maxChars)} characters</Tag>}
      <span title={resume.error ?? undefined}>
        <Tag tone={tone}>
          {processing && spinner}
          {label}
        </Tag>
      </span>
      <CrossButton label="Remove" disabled={processing} onClick={() => onRemove(resume)} />
    </Row>
  );
}
