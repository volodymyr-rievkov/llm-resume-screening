import { QueryClientProvider } from "@tanstack/react-query";
import { render, renderHook } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router";
import { App } from "@/app/App";
import { createQueryClient } from "@/app/query-client";

function LocationProbe({ onPath }: { onPath: (path: string) => void }) {
  onPath(useLocation().pathname);
  return null;
}

/** The whole app at `path`, with fresh providers and a memory router. */
export function renderApp(path: string, { strict = false } = {}) {
  const user = userEvent.setup();
  const queryClient = createQueryClient();
  let currentPath = path;
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        <LocationProbe
          onPath={(next) => {
            currentPath = next;
          }}
        />
      </MemoryRouter>
    </QueryClientProvider>,
    { reactStrictMode: strict },
  );
  return { ...view, user, queryClient, currentPath: () => currentPath };
}

/** A hook under a fresh query client. */
export function renderQuery<T>(hook: () => T) {
  const queryClient = createQueryClient();
  const view = renderHook(hook, {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    ),
  });
  return { ...view, queryClient };
}
