import { createContext, type ReactNode, useCallback, useContext, useState } from "react";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { useResultsDownload } from "@/results/results-file";

export interface ConfirmOptions {
  title: string;
  body: string;
  confirmLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
  offerCsv?: boolean;
}

type Confirm = (options: ConfirmOptions) => Promise<boolean>;

interface Question {
  options: ConfirmOptions;
  resolve: (confirmed: boolean) => void;
}

/** A white button with a visible border, as the mockup has it. */
const NEUTRAL = "border-line-strong bg-surface";

const ConfirmContext = createContext<Confirm | null>(null);

/** Asks the user in the one dialog of the app; resolves to whether they confirmed. */
export function useConfirm(): Confirm {
  const confirm = useContext(ConfirmContext);
  if (!confirm) throw new Error("useConfirm needs a ConfirmProvider.");
  return confirm;
}

function CsvOffer({ sessionId }: { sessionId: string }) {
  const { available, download } = useResultsDownload(sessionId);
  if (!available) return null;
  return (
    <Button variant="outline" className={`mr-auto ${NEUTRAL}`} onClick={download}>
      Download CSV
    </Button>
  );
}

interface ConfirmProviderProps {
  sessionId: string;
  /** Takes the question off the screen for good, when something else has to be said. */
  hidden?: boolean;
  children: ReactNode;
}

export function ConfirmProvider({ sessionId, hidden = false, children }: ConfirmProviderProps) {
  const [question, setQuestion] = useState<Question | null>(null);
  const confirm = useCallback<Confirm>((options) => new Promise((resolve) => setQuestion({ options, resolve })), []);
  const answer = (confirmed: boolean) => {
    question?.resolve(confirmed);
    setQuestion(null);
  };

  return (
    <ConfirmContext value={confirm}>
      {children}
      {question && !hidden && (
        <AlertDialog open onOpenChange={() => answer(false)}>
          <AlertDialogContent className="gap-2 rounded-2xl p-6 data-[size=default]:max-w-[min(480px,92vw)] data-[size=default]:sm:max-w-[480px]">
            <AlertDialogTitle className="text-lg font-semibold">{question.options.title}</AlertDialogTitle>
            <AlertDialogDescription className="text-[15px]">{question.options.body}</AlertDialogDescription>
            <div className="mt-3.5 flex flex-wrap justify-end gap-2">
              {question.options.offerCsv && <CsvOffer sessionId={sessionId} />}
              <AlertDialogCancel className={NEUTRAL}>{question.options.cancelLabel ?? "Cancel"}</AlertDialogCancel>
              <Button
                variant={question.options.destructive ? "destructive" : "default"}
                className={question.options.destructive ? "bg-bad text-surface hover:bg-bad/90" : undefined}
                onClick={() => answer(true)}
              >
                {question.options.confirmLabel}
              </Button>
            </div>
          </AlertDialogContent>
        </AlertDialog>
      )}
    </ConfirmContext>
  );
}
