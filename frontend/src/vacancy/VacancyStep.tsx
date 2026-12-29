import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { Notice } from "@/components/Notice";
import { Spinner } from "@/components/Spinner";
import { Button } from "@/components/ui/button";
import { shorten } from "@/lib/text";
import { useLoaded } from "@/session/useLoaded";
import { ExtractBar } from "./ExtractBar";
import { textHint } from "./text-hint";
import { useExtraction } from "./useExtraction";
import { useFileLoad } from "./useFileLoad";
import { useVacancyForm, type VacancyForm } from "./useVacancyForm";
import { VacancyEditor } from "./VacancyEditor";

function TryAgain({ disabled, onClick }: { disabled?: boolean; onClick: () => void }) {
  return (
    <Button variant="outline" className={NEUTRAL_BUTTON} disabled={disabled} onClick={onClick}>
      Try again
    </Button>
  );
}

function Editing({ sessionId, form }: { sessionId: string; form: VacancyForm }) {
  const { config } = useLoaded();
  const extraction = useExtraction(sessionId);
  const files = useFileLoad(form, config, extraction.running);
  const hint = textHint(form.value.text, config);

  const start = (action: typeof extraction.extract | typeof extraction.retry) => {
    files.clearProblem();
    return action(form.value);
  };

  return (
    <>
      {files.problem && <Notice tone="bad">{files.problem}</Notice>}
      {extraction.failure && !extraction.running && (
        <Notice tone="bad" action={<TryAgain disabled={hint !== null} onClick={() => start(extraction.retry)} />}>
          {extraction.failure} Your text is kept.
        </Notice>
      )}
      <VacancyEditor form={form} config={config} readOnly={extraction.running} onFile={files.load} />
      <ExtractBar
        hint={hint}
        running={extraction.running}
        label={extraction.label}
        onExtract={() => start(extraction.extract)}
        onCut={() => form.edit({ text: shorten(form.value.text, config.max_text_chars) })}
      />
    </>
  );
}

/** The editor, once the vacancy it has to show is there. */
export function VacancyStep({ sessionId }: { sessionId: string }) {
  const form = useVacancyForm(sessionId);
  const { missing } = form;
  if (missing?.error && !missing.isFetching) {
    return (
      <Notice tone="bad" action={<TryAgain onClick={() => missing.refetch()} />}>
        {missing.error.message}
      </Notice>
    );
  }
  if (missing) return <Spinner />;
  return <Editing sessionId={sessionId} form={form} />;
}
