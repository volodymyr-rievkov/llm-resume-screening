import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { toast } from "sonner";
import { afterAll, afterEach, vi } from "vitest";
import { server } from "./server";

// Listen at import time: the API client keeps the `fetch` that exists when it is created.
server.listen({ onUnhandledRequest: "error" });

// jsdom has no scrolling.
window.scrollTo = () => {};

afterEach(() => {
  // A new `Toaster` would show the toasts of earlier tests again.
  toast.dismiss();
  cleanup();
  server.resetHandlers();
  localStorage.clear();
  sessionStorage.clear();
  // jsdom draws its animation frames with an interval: one left on a fake clock would stop them for the whole file.
  if (vi.isFakeTimers()) vi.advanceTimersByTime(100);
  vi.useRealTimers();
  vi.restoreAllMocks();
});

afterAll(() => server.close());
