import { useRef } from "react";
import { toast } from "sonner";
import type { Config } from "@/api/types";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { Tag } from "@/components/Tag";
import { Button } from "@/components/ui/button";
import { formatMegabytes, formatNumber } from "@/lib/format";
import { formatExtensions } from "@/lib/read-file";
import { charCount } from "@/lib/text";
import type { VacancyForm } from "./useVacancyForm";

interface EditorFooterProps {
  form: VacancyForm;
  config: Config;
  readOnly: boolean;
  onFile: (file: File | undefined) => void;
}

function FilePicker({ config, readOnly, onFile }: Omit<EditorFooterProps, "form">) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button variant="outline" className={NEUTRAL_BUTTON} disabled={readOnly} onClick={() => input.current?.click()}>
        Upload a file
      </Button>
      <input
        ref={input}
        type="file"
        aria-label="Vacancy file"
        className="hidden"
        accept={config.file_extensions.join(",")}
        onChange={(event) => {
          onFile((event.target.files as FileList)[0]);
          // The same file can then be chosen again.
          event.target.value = "";
        }}
      />
      <span className="text-[13px] text-muted">
        {formatExtensions(config.file_extensions)}, up to {formatMegabytes(config.max_file_bytes)}
      </span>
    </>
  );
}

function LoadedFile({ name, readOnly, onRemove }: { name: string; readOnly: boolean; onRemove: () => void }) {
  return (
    <>
      <Tag tone="accent">Loaded from {name}</Tag>
      <Button
        variant="link"
        className="h-auto p-0 text-[13px] text-accent-dark underline underline-offset-3"
        disabled={readOnly}
        onClick={onRemove}
      >
        Remove file
      </Button>
    </>
  );
}

export function EditorFooter({ form, config, readOnly, onFile }: EditorFooterProps) {
  const { file, text } = form.value;
  const length = charCount(text);
  const counter = `${formatNumber(length)} / ${formatNumber(config.max_text_chars)}`;

  const removeFile = () => {
    form.edit({ file: null });
    toast("File removed, the text stays");
  };

  return (
    <div className="flex min-h-13 flex-wrap items-center gap-2.5 border-t border-line py-2.5 pr-3 pl-4.5">
      {file ? (
        <LoadedFile name={file.name} readOnly={readOnly} onRemove={removeFile} />
      ) : (
        <FilePicker config={config} readOnly={readOnly} onFile={onFile} />
      )}
      {form.edited && <Tag tone="warn">Edited</Tag>}
      <span className="ml-auto text-[13px] text-muted tabular-nums">
        {length > config.max_text_chars ? <Tag tone="bad">{counter}</Tag> : counter}
      </span>
    </div>
  );
}
