import { toast } from "sonner";
import type { ApiError } from "@/api/errors";

/** Tells the user why an action failed; a missing session has its own dialog. */
export function showError(error: ApiError) {
  if (error.code !== "session_not_found") toast.error(error.message);
}
