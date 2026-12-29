import { Loader2Icon } from "lucide-react";
import { useId } from "react";
import { Button } from "@/components/ui/button";

interface ExtractBarProps {
  hint: { over: boolean; message: string } | null;
  running: boolean;
  label: string;
  onExtract: () => void;
  onCut: () => void;
}

/** The hint about the text and the one button of the step. */
export function ExtractBar({ hint, running, label, onExtract, onCut }: ExtractBarProps) {
  const hintId = useId();
  const shown = running ? null : hint;

  return (
    <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
      <span className="text-sm text-muted">
        <span id={hintId} role="status" className={shown?.over ? "text-bad" : undefined}>
          {shown?.message}
        </span>
        {shown?.over && (
          <Button
            variant="link"
            className="ml-2 h-auto p-0 text-accent-dark underline underline-offset-3"
            onClick={onCut}
          >
            Cut the end
          </Button>
        )}
      </span>
      <Button
        className="ml-auto h-11 px-5 text-[15px]"
        disabled={running || hint !== null}
        aria-describedby={hintId}
        onClick={onExtract}
      >
        {running && <Loader2Icon aria-hidden="true" className="animate-spin" />}
        {running ? "Extracting requirements" : label}
      </Button>
    </div>
  );
}
