import { client, fileUpload, request } from "@/api/client";
import type { ApiError } from "@/api/errors";
import type { Config } from "@/api/types";
import { formatMegabytes } from "./format";

export type FileLimits = Pick<Config, "file_extensions" | "max_file_bytes">;

/** Why a file gave no text: `known` is a short reason to show with the file name, else a whole sentence. */
export class FileProblem extends Error {
  readonly known: boolean;

  constructor(message: string, known: boolean) {
    super(message);
    this.known = known;
  }
}

/** "TXT, PDF" */
export function formatExtensions(extensions: string[]): string {
  return extensions.map((extension) => extension.slice(1).toUpperCase()).join(", ");
}

/** The text of a file as the server reads it; a file that breaks a limit is not sent. */
export async function readFileText(file: File, limits: FileLimits): Promise<string> {
  const name = file.name.toLowerCase();
  if (!limits.file_extensions.some((extension) => name.endsWith(extension))) {
    throw new FileProblem("Format not supported", true);
  }
  if (file.size > limits.max_file_bytes) {
    throw new FileProblem(`Larger than ${formatMegabytes(limits.max_file_bytes)}`, true);
  }
  try {
    return (await request(client.POST("/api/files/text", fileUpload(file)))).text;
  } catch (error) {
    const { code, message } = error as ApiError;
    if (code === "text_too_short") throw new FileProblem("No text found", true);
    throw new FileProblem(message, false);
  }
}
