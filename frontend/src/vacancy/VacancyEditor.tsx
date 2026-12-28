import { type DragEvent, useState } from "react";
import type { Config } from "@/api/types";
import { EditorFooter } from "./EditorFooter";
import type { VacancyForm } from "./useVacancyForm";

const hasFiles = (event: DragEvent) => event.dataTransfer.types.includes("Files");

/** The whole editor takes one dropped file; dragged text is left to the fields. */
function useFileDrop(onFile: (file: File | undefined) => void) {
  const [over, setOver] = useState(false);
  return {
    over,
    handlers: {
      onDragOver: (event: DragEvent) => {
        if (!hasFiles(event)) return;
        event.preventDefault();
        setOver(true);
      },
      onDragLeave: (event: DragEvent) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      },
      onDrop: (event: DragEvent) => {
        if (!hasFiles(event)) return;
        event.preventDefault();
        setOver(false);
        onFile(event.dataTransfer.files[0]);
      },
    },
  };
}

interface VacancyEditorProps {
  form: VacancyForm;
  config: Config;
  readOnly: boolean;
  onFile: (file: File | undefined) => void;
}

export function VacancyEditor({ form, config, readOnly, onFile }: VacancyEditorProps) {
  const { over, handlers } = useFileDrop(onFile);
  const colours = over
    ? "border-dashed border-accent bg-accent-soft"
    : "border-line bg-surface focus-within:border-accent";

  return (
    <fieldset
      aria-label="Vacancy editor"
      className={`min-w-0 overflow-hidden rounded-xl border ${colours}`}
      {...handlers}
    >
      <input
        aria-label="Vacancy name"
        placeholder="Vacancy name (optional)"
        maxLength={config.max_vacancy_name_chars}
        readOnly={readOnly}
        value={form.value.name}
        onChange={(event) => form.edit({ name: event.target.value })}
        onBlur={form.saveName}
        className="w-full bg-transparent px-4.5 pt-4 pb-1.5 text-lg font-semibold outline-none placeholder:text-faint"
      />
      <textarea
        aria-label="Vacancy text"
        placeholder="Paste the vacancy text"
        readOnly={readOnly}
        value={form.value.text}
        onChange={(event) => form.edit({ text: event.target.value })}
        className="block h-85 w-full resize-y bg-transparent px-4.5 pt-2 pb-4 outline-none placeholder:text-faint"
      />
      <EditorFooter form={form} config={config} readOnly={readOnly} onFile={onFile} />
    </fieldset>
  );
}
