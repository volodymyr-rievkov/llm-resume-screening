import { QueryClient } from "@tanstack/react-query";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      // `always`: the backend is local, so it answers without a network too.
      queries: { retry: false, refetchOnWindowFocus: false, staleTime: 0, networkMode: "always" },
      mutations: { networkMode: "always" },
    },
  });
}
