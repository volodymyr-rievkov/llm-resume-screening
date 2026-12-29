import { Loader2Icon } from "lucide-react";
import { type KeyboardEvent, useId, useRef, useState } from "react";
import { ApiError } from "@/api/errors";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { formatNumber, plural } from "@/lib/format";
import { ignoreHeldEnter } from "@/lib/ignore-held-enter";
import { charCount } from "@/lib/text";
import type { ChangeResult } from "./useRequirementChange";

interface RequirementDialogProps {
  title: string;
  description?: string;
  submitLabel: string;
  initial: string;
  maxLength: number;
  /** Called with a new, non-empty text only. */
  onSubmit: (text: string) => Promise<ChangeResult>;
  onClose: () => void;
}

/** The text and its way to the server: the dialog closes only once the change is stored. */
function useRequirementText({ initial, maxLength, onSubmit, onClose }: RequirementDialogProps) {
  const [text, setText] = useState(initial);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cleaned = text.trim();
  const excess = charCount(cleaned) - maxLength;

  const edit = (next: string) => {
    setText(next);
    setError(null);
  };

  const submit = async () => {
    if (pending || excess > 0) return;
    if (!cleaned || cleaned === initial.trim()) return onClose();
    setPending(true);
    setError(null);
    const result = await onSubmit(cleaned);
    if (result === "applied") return onClose();
    setPending(false);
    // A session that is gone has its own dialog.
    if (result instanceof ApiError && result.code !== "session_not_found") setError(result.message);
  };

  return { text, pending, error, excess, edit, submit };
}

function Hint({
  id,
  error,
  excess,
  maxLength,
}: {
  id: string;
  error: string | null;
  excess: number;
  maxLength: number;
}) {
  const limit =
    excess > 0 ? `${plural(excess, "character")} over the limit` : `Up to ${formatNumber(maxLength)} characters`;
  return (
    <>
      <span className={`text-[13px] tabular-nums ${excess > 0 ? "text-bad" : "text-muted"}`}>{limit}</span>
      {error && (
        <p id={id} role="alert" className="text-sm text-bad">
          {error}
        </p>
      )}
    </>
  );
}

export function RequirementDialog(props: RequirementDialogProps) {
  const { title, description, submitLabel, maxLength, onClose } = props;
  const { text, pending, error, excess, edit, submit } = useRequirementText(props);
  const field = useRef<HTMLTextAreaElement>(null);
  const errorId = useId();

  const submitFromButton = () => {
    // The button gets disabled, and a question that is declined gives the focus back.
    field.current?.focus();
    submit();
  };

  const submitOnEnter = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || event.shiftKey || event.repeat || event.nativeEvent.isComposing) return;
    event.preventDefault();
    submit();
  };

  return (
    <Dialog open onOpenChange={() => !pending && onClose()}>
      <DialogContent
        showCloseButton={false}
        className="gap-2 rounded-2xl p-6 sm:max-w-[480px]"
        onKeyDown={ignoreHeldEnter}
      >
        <DialogTitle className="text-lg font-semibold">{title}</DialogTitle>
        {description && <DialogDescription className="text-[15px]">{description}</DialogDescription>}
        <Textarea
          ref={field}
          aria-label="Requirement text"
          aria-describedby={error ? errorId : undefined}
          className="mt-1.5 field-sizing-fixed h-[84px] resize-none text-[15px] md:text-[15px]"
          maxLength={maxLength}
          readOnly={pending}
          value={text}
          onChange={(event) => edit(event.target.value)}
          onKeyDown={submitOnEnter}
        />
        <Hint id={errorId} error={error} excess={excess} maxLength={maxLength} />
        <div className="mt-3.5 flex justify-end gap-2">
          <Button variant="outline" className={NEUTRAL_BUTTON} disabled={pending} onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={pending || excess > 0} onClick={submitFromButton}>
            {pending && <Loader2Icon aria-hidden="true" className="animate-spin" />}
            {submitLabel}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
