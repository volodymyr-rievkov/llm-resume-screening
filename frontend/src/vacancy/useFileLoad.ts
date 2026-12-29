import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import type { Config } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { type FileProblem, readFileText } from "@/lib/read-file";
import { shorten } from "@/lib/text";
import { isStopped, useUploadStore } from "@/session/drafts";
import type { VacancyForm } from "./useVacancyForm";

/** "senior_python-developer.pdf" → "senior python developer" */
function nameFrom(fileName: string, maxChars: number): string {
  return shorten(fileName.replace(/\.[^.]*$/, "").replace(/[_-]+/g, " "), maxChars);
}

/** Whether a file is still wanted after a wait, given `isBlocked` as it is by then. */
function useLateFiles(isBlocked: () => boolean) {
  const { queue } = useUploadStore();
  const last = useRef(0);
  const left = useRef(false);
  useEffect(() => {
    left.current = false;
    return () => {
      left.current = true;
    };
  }, []);

  /** Takes the place of the file before it; returns the check, which says when the step was left. */
  return (fileName: string) => {
    last.current += 1;
    const number = last.current;
    return () => {
      if (isBlocked() || isStopped(queue) || number !== last.current) return true;
      if (left.current) toast(`${fileName} was not loaded because you left the step`);
      return left.current;
    };
  };
}

/** Puts the text of a file into the editor, asking before it replaces another text. */
export function useFileLoad(form: VacancyForm, config: Config, blocked: boolean) {
  const confirm = useConfirm();
  const [problem, setProblem] = useState<string | null>(null);
  // As it is when the file has been read, not when it was chosen.
  const latest = useRef({ text: form.value.text, blocked });
  latest.current = { text: form.value.text, blocked };

  const startFile = useLateFiles(() => latest.current.blocked);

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
    const isLate = startFile(file.name);
    let loaded: string;
    try {
      loaded = await readFileText(file, config);
    } catch (error) {
      if (isLate()) return;
      const { message, known } = error as FileProblem;
      setProblem(known ? `${file.name}: ${message}.` : message);
      return;
    }
    if (isLate()) return;
    setProblem(null);
    if (!(await mayReplace(file.name, loaded)) || isLate()) return;
    const name = nameFrom(file.name, config.max_vacancy_name_chars);
    form.edit({ name, text: loaded, file: { name: file.name, text: loaded } });
  };

  return { problem, clearProblem: () => setProblem(null), load };
}
