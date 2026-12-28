import { expect, it } from "vitest";
import { createQueryClient } from "./query-client";

it("does not retry, refetch on focus or keep data fresh", () => {
  expect(createQueryClient().getDefaultOptions().queries).toEqual({
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 0,
  });
});
