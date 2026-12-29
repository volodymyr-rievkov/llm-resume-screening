import { createContext, type ReactNode, useCallback, useContext, useRef, useState } from "react";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { ignoreHeldEnter } from "@/lib/ignore-held-enter";
import { useResultsDownload } from "@/results/results-file";

export interface ConfirmOptions {
  title: string;
  body: string;
  confirmLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
  offerCsv?: boolean;
  /** `false`: the focus starts on the cancel button, so one Enter changes nothing. */
  confirmOnEnter?: boolean;
  /** Confirmed, it declines the questions that wait: they are about a session that goes away. */
  endsSession?: boolean;
}

type Confirm = (options: ConfirmOptions) => Promise<boolean>;

interface Question {
  id: number;
  options: ConfirmOptions;
  resolve: (confirmed: boolean) => void;
}

const ConfirmContext = createContext<Confirm | null>(null);

/** Asks the user in the one dialog of the app, after the questions before it; resolves to whether they confirmed. */
export function useConfirm(): Confirm {
  const confirm = useContext(ConfirmContext);
  if (!confirm) throw new Error("useConfirm needs a ConfirmProvider.");
  return confirm;
}

function CsvOffer({ sessionId }: { sessionId: string }) {
  const { available, download } = useResultsDownload(sessionId);
  if (!available) return null;
  return (
    <Button variant="outline" className={`mr-auto ${NEUTRAL_BUTTON}`} onClick={download}>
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
  const [questions, setQuestions] = useState<Question[]>([]);
  const question = questions[0];
  const asked = useRef(0);
  const confirm = useCallback<Confirm>((options) => {
    const id = ++asked.current;
    return new Promise((resolve) => setQuestions((waiting) => [...waiting, { id, options, resolve }]));
  }, []);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  const answer = (asked: Question, confirmed: boolean) => {
    const answered = confirmed && asked.options.endsSession ? questions : [asked];
    for (const one of answered) one.resolve(confirmed && one === asked);
    setQuestions((waiting) => waiting.filter((one) => !answered.includes(one)));
  };

  return (
    <ConfirmContext value={confirm}>
      {children}
      {question && !hidden && (
        <AlertDialog key={question.id} open onOpenChange={() => answer(question, false)}>
          <AlertDialogContent
            className="gap-2 rounded-2xl p-6 data-[size=default]:max-w-[min(480px,92vw)] data-[size=default]:sm:max-w-[480px]"
            initialFocus={question.options.confirmOnEnter === false ? cancelButton : confirmButton}
            onKeyDown={ignoreHeldEnter}
          >
            <AlertDialogTitle className="text-lg font-semibold">{question.options.title}</AlertDialogTitle>
            <AlertDialogDescription className="text-[15px]">{question.options.body}</AlertDialogDescription>
            <div className="mt-3.5 flex flex-wrap justify-end gap-2">
              {question.options.offerCsv && <CsvOffer sessionId={sessionId} />}
              <AlertDialogCancel ref={cancelButton} className={NEUTRAL_BUTTON}>
                {question.options.cancelLabel ?? "Cancel"}
              </AlertDialogCancel>
              <Button
                ref={confirmButton}
                variant={question.options.destructive ? "destructive" : "default"}
                className={question.options.destructive ? "bg-bad text-surface hover:bg-bad/90" : undefined}
                onClick={() => answer(question, true)}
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
