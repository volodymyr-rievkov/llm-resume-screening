import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { client, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queries";
import type { Config } from "@/api/types";
import { plural } from "@/lib/format";
import { type FileProblem, readFileText } from "@/lib/read-file";
import { charCount, shorten } from "@/lib/text";
import { isStopped, type LocalFile, type UploadOutcome, useUploadStore } from "@/session/drafts";
import { useLoaded } from "@/session/useLoaded";

export type TooLongFile = Extract<LocalFile, { state: "too_long" }>;

type RowState = LocalFile extends infer File ? (File extends LocalFile ? Omit<File, "key" | "name"> : never) : never;

interface Row {
  key: string;
  name: string;
}

/** "27 added, 2 duplicates, 1 rejected, 1 too long", without the parts that are zero. */
function summary(outcomes: UploadOutcome[]): string {
  const count = (outcome: UploadOutcome) => outcomes.filter((one) => one === outcome).length;
  const part = (outcome: UploadOutcome, words: (n: number) => string) =>
    count(outcome) > 0 ? words(count(outcome)) : null;
  return [
    part("added", (n) => `${n} added`),
    part("duplicate", (n) => plural(n, "duplicate")),
    part("rejected", (n) => `${n} rejected`),
    part("too_long", (n) => `${n} too long`),
  ]
    .filter(Boolean)
    .join(", ");
}

/** Why the server did not take a resume, as a row says it. */
function refusalReason({ code, message }: ApiError, config: Config): string {
  if (code === "text_too_short") return "No text found";
  if (code === "resume_limit_reached") return `Limit of ${config.max_resumes_per_session} resumes reached`;
  return message;
}

type Store = ReturnType<typeof useUploadStore>;

/** The steps of one file. They go on when the page is left, and end with the session. */
function uploader(sessionId: string, config: Config, queryClient: QueryClient, { setFiles, queue }: Store) {
  const set = ({ key, name }: Row, state: RowState) =>
    setFiles((files) => files.map((file) => (file.key === key ? { key, name, ...state } : file)));
  const remove = (key: string) => setFiles((files) => files.filter((file) => file.key !== key));
  const reject = (row: Row, reason: string): UploadOutcome => {
    set(row, { state: "rejected", reason });
    return "rejected";
  };

  const send = async (row: Row, text: string, shortened: boolean): Promise<UploadOutcome | null> => {
    const params = { path: { session_id: sessionId } };
    const body = { filename: row.name, text, shortened };
    try {
      const added = await request(client.POST("/api/sessions/{session_id}/resumes", { params, body }));
      if (isStopped(queue)) return null;
      if (added.duplicate) {
        set(row, { state: "duplicate", of: added.resume.filename });
        return "duplicate";
      }
      // The row goes once the list has the resume.
      await queryClient.invalidateQueries({ queryKey: queryKeys.session(sessionId) });
      remove(row.key);
      return "added";
    } catch (error) {
      if ((error as ApiError).code !== "session_not_found")
        return reject(row, refusalReason(error as ApiError, config));
      queue.ended = true;
      return null;
    }
  };

  const read = async (row: Row, file: File): Promise<UploadOutcome | null> => {
    let text: string;
    try {
      text = await readFileText(file, config);
    } catch (error) {
      return reject(row, (error as FileProblem).message);
    }
    if (isStopped(queue)) return null;
    const over = charCount(text) - config.max_text_chars;
    if (over <= 0) return send(row, text, false);
    set(row, { state: "too_long", text, over });
    return "too_long";
  };

  return { set, remove, send, read };
}

/** Runs the job after those before it; the last one to finish sums them all up. */
function enqueue({ queue }: Store, job: () => Promise<UploadOutcome | null>) {
  queue.waiting += 1;
  queue.tail = queue.tail.then(async () => {
    const outcome = isStopped(queue) ? null : await job();
    if (outcome) queue.outcomes.push(outcome);
    queue.waiting -= 1;
    if (queue.waiting > 0) return;
    const message = summary(queue.outcomes.splice(0));
    if (message && !isStopped(queue)) toast(message);
  });
}

/** The files that are being added to the session, one at a time. */
export function useUpload(sessionId: string) {
  const { config } = useLoaded();
  const store = useUploadStore();
  const steps = uploader(sessionId, config, useQueryClient(), store);

  const add = (chosen: File[]) => {
    for (const file of chosen) {
      store.queue.keys += 1;
      const row = { key: `upload-${store.queue.keys}`, name: file.name };
      store.setFiles((files) => [...files, { ...row, state: "reading" }]);
      enqueue(store, () => steps.read(row, file));
    }
  };

  const shortenAndAdd = (files: TooLongFile[]) => {
    for (const file of files) {
      steps.set(file, { state: "reading" });
      enqueue(store, () => steps.send(file, shorten(file.text, config.max_text_chars), true));
    }
  };

  return { files: store.files, add, shorten: shortenAndAdd, dismiss: steps.remove };
}
