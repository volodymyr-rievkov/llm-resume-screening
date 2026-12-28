import createClient from "openapi-fetch";
import { toApiError } from "./errors";
import type { paths } from "./schema";

export const client = createClient<paths>({ baseUrl: window.location.origin });

const sessionListeners = new Set<() => void>();

/** Calls back for every answer of an existing session; returns a function that stops it. */
export function onSessionResponse(callback: () => void): () => void {
  sessionListeners.add(callback);
  return () => sessionListeners.delete(callback);
}

client.use({
  onResponse({ schemaPath, response }) {
    if (!schemaPath.includes("/sessions/{session_id}") || response.status === 404) return;
    for (const callback of sessionListeners) callback();
  },
});

type Call<T> = Promise<{ data?: T; error?: unknown; response: Response }>;

/** The data of a call, or an `ApiError`. */
export async function request<T>(call: Call<T>): Promise<T> {
  const { data, error, response } = await call.catch((cause: unknown) => {
    // Only the body of a successful answer is parsed as JSON; anything else is a rejected `fetch`.
    throw cause instanceof SyntaxError ? toApiError(200) : toApiError(null);
  });
  if (!response.ok) throw toApiError(response.status, error);
  return data as T;
}

/** The options of a file upload call. */
export function fileUpload(file: File) {
  return {
    // The generated type of a binary field is `string`; the serializer sends the file itself.
    body: { file: file as unknown as string },
    bodySerializer: () => {
      const form = new FormData();
      form.append("file", file);
      return form;
    },
  };
}
