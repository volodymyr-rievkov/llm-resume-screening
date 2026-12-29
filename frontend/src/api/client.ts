import createClient from "openapi-fetch";
import { toApiError } from "./errors";
import type { paths } from "./schema";

export const client = createClient<paths>({ baseUrl: window.location.origin });

const sessionListeners = new Set<() => void>();

/** Calls back for every answer of the backend for an existing session; returns a function that stops it. */
export function onSessionResponse(callback: () => void): () => void {
  sessionListeners.add(callback);
  return () => sessionListeners.delete(callback);
}

const notFoundListeners = new Set<(sessionId: string) => void>();

/** Calls back with the id of a session the server no longer has; returns a function that stops it. */
export function onSessionNotFound(callback: (sessionId: string) => void): () => void {
  notFoundListeners.add(callback);
  return () => notFoundListeners.delete(callback);
}

async function isSessionGone(response: Response): Promise<boolean> {
  const body: unknown = await response
    .clone()
    .json()
    .catch(() => undefined);
  return toApiError(response.status, body).code === "session_not_found";
}

client.use({
  async onResponse({ schemaPath, params, response }) {
    if (!schemaPath.includes("/sessions/{session_id}")) return;
    // The proxy answers 5xx while the backend is down: nothing was extended then.
    if (response.status >= 500) return;
    if (response.status !== 404) {
      for (const callback of sessionListeners) callback();
    } else if (await isSessionGone(response)) {
      const { session_id } = params.path as { session_id: string };
      for (const callback of notFoundListeners) callback(session_id);
    }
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
