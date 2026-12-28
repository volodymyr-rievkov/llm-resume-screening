import { useRef, useState } from "react";
import type { Config } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { type FileProblem, readFileText } from "@/lib/read-file";
import { shorten } from "@/lib/text";
import type { VacancyForm } from "./useVacancyForm";

/** "senior_python-developer.pdf" → "senior python developer" */
function nameFrom(fileName: string, maxChars: number): string {
  return shorten(fileName.replace(/\.[^.]*$/, "").replace(/[_-]+/g, " "), maxChars);
}

/** Puts the text of a file into the editor, asking before it replaces another text. */
export function useFileLoad(form: VacancyForm, config: Config, blocked: boolean) {
  const confirm = useConfirm();
  const [problem, setProblem] = useState<string | null>(null);
  // As it is when the file has been read, not when it was chosen.
  const latest = useRef({ text: form.value.text, blocked });
  latest.current = { text: form.value.text, blocked };

  const mayReplace = async (fileName: string, next: string) =>
    !latest.current.text.trim() ||
    latest.current.text === next ||
    confirm({
      title: "Replace the current text?",
      body: `The text from ${fileName} will replace what is in the field now.`,
      confirmLabel: "Replace text",
    });

  const load = async (file: File | undefined) => {
    if (!file || blocked) return;
    let loaded: string;
    try {
      loaded = await readFileText(file, config);
    } catch (error) {
      const { message, known } = error as FileProblem;
      setProblem(known ? `${file.name}: ${message}.` : message);
      return;
    }
    if (latest.current.blocked) return;
    setProblem(null);
    if (!(await mayReplace(file.name, loaded))) return;
    const name = nameFrom(file.name, config.max_vacancy_name_chars);
    form.edit({ name, text: loaded, file: { name: file.name, text: loaded } });
  };

  return { problem, clearProblem: () => setProblem(null), load };
}
