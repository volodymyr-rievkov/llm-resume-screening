import { toast } from "sonner";
import { expect, it, vi } from "vitest";
import { ApiError } from "@/api/errors";
import { showError } from "./show-error";

it("shows the message of an error", () => {
  const shown = vi.spyOn(toast, "error");

  showError(new ApiError("network", "Cannot reach the server.", null));

  expect(shown).toHaveBeenCalledExactlyOnceWith("Cannot reach the server.");
});

it("says nothing about a missing session, which has its own dialog", () => {
  const shown = vi.spyOn(toast, "error");

  showError(new ApiError("session_not_found", "Session not found.", 404));

  expect(shown).not.toHaveBeenCalled();
});
