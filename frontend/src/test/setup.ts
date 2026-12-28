import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { toast } from "sonner";
import { afterAll, afterEach, vi } from "vitest";
import { server } from "./server";

// Listen at import time: the API client keeps the `fetch` that exists when it is created.
server.listen({ onUnhandledRequest: "error" });

afterEach(() => {
  // A new `Toaster` would show the toasts of earlier tests again.
  toast.dismiss();
  cleanup();
  server.resetHandlers();
  localStorage.clear();
  sessionStorage.clear();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

afterAll(() => server.close());
