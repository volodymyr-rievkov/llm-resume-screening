import { type KeyboardEvent, useState } from "react";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { formatNumber } from "@/lib/format";
import { ignoreHeldEnter } from "@/lib/ignore-held-enter";

interface RequirementDialogProps {
  title: string;
  description?: string;
  submitLabel: string;
  initial: string;
  maxLength: number;
  /** Called with a new, non-empty text only. */
  onSubmit: (text: string) => void;
  onClose: () => void;
}

export function RequirementDialog(props: RequirementDialogProps) {
  const { title, description, submitLabel, initial, maxLength, onSubmit, onClose } = props;
  const [text, setText] = useState(initial);

  const submit = () => {
    const cleaned = text.trim();
    onClose();
    if (cleaned && cleaned !== initial.trim()) onSubmit(cleaned);
  };

  const submitOnEnter = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || event.shiftKey || event.repeat || event.nativeEvent.isComposing) return;
    event.preventDefault();
    submit();
  };

  return (
    <Dialog open onOpenChange={onClose}>
      <DialogContent
        showCloseButton={false}
        className="gap-2 rounded-2xl p-6 sm:max-w-[480px]"
        onKeyDown={ignoreHeldEnter}
      >
        <DialogTitle className="text-lg font-semibold">{title}</DialogTitle>
        {description && <DialogDescription className="text-[15px]">{description}</DialogDescription>}
        <Textarea
          aria-label="Requirement text"
          className="mt-1.5 field-sizing-fixed h-[84px] resize-none text-[15px] md:text-[15px]"
          maxLength={maxLength}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={submitOnEnter}
        />
        <span className="text-[13px] text-muted tabular-nums">Up to {formatNumber(maxLength)} characters</span>
        <div className="mt-3.5 flex justify-end gap-2">
          <Button variant="outline" className={NEUTRAL_BUTTON} onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={submit}>{submitLabel}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
