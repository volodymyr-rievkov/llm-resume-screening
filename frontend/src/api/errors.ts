const UNEXPECTED_MESSAGE = "The server gave an unexpected answer. Check that the backend is running.";
const NETWORK_MESSAGE = "Cannot reach the server. Check that the backend is running.";

/** A failed API call; see docs/specs/resume-screening-prototype/ui.md section 11.2. */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number | null;

  constructor(code: string, message: string, status: number | null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

function backendDetail(body: unknown): { code: string; message: string } | undefined {
  const detail = (body as { detail?: { code?: unknown; message?: unknown } | null } | null | undefined)?.detail;
  if (typeof detail?.code !== "string" || typeof detail.message !== "string") return undefined;
  return { code: detail.code, message: detail.message };
}

/** `status` is null when there was no answer at all. */
export function toApiError(status: number | null, body?: unknown): ApiError {
  if (status === null) return new ApiError("network", NETWORK_MESSAGE, null);
  const detail = backendDetail(body);
  if (detail) return new ApiError(detail.code, detail.message, status);
  return new ApiError("unexpected", UNEXPECTED_MESSAGE, status);
}
