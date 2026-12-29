import { onlineManager } from "@tanstack/react-query";
import { expect, it, onTestFinished, vi } from "vitest";
import { createQueryClient } from "./query-client";

it("does not retry, refetch on focus, keep data fresh or wait for a network", () => {
  expect(createQueryClient().getDefaultOptions()).toEqual({
    queries: { retry: false, refetchOnWindowFocus: false, staleTime: 0, networkMode: "always" },
    mutations: { networkMode: "always" },
  });
});

it("sends requests also when the browser reports no network", async () => {
  onlineManager.setOnline(false);
  onTestFinished(() => onlineManager.setOnline(true));
  const queryClient = createQueryClient();
  const queryFn = vi.fn(async () => "read");
  const mutationFn = vi.fn(async () => "changed");

  queryClient.fetchQuery({ queryKey: ["one"], queryFn });
  queryClient.getMutationCache().build(queryClient, { mutationFn }).execute(undefined);

  await vi.waitFor(() => expect([queryFn, mutationFn].map((fn) => fn.mock.calls.length)).toEqual([1, 1]));
});
