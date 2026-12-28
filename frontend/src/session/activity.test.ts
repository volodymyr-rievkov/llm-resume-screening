import { renderHook } from "@testing-library/react";
import { http } from "msw";
import { describe, expect, it } from "vitest";
import { client } from "@/api/client";
import { advance, useFakeClock } from "@/test/clock";
import { server } from "@/test/server";
import { serveSession, sessionGone } from "@/test/session-backend";
import { markActivity, timeLeft, useTimeLeft } from "./activity";

const TTL = 86_400_000;
const session = () => client.GET("/api/sessions/{session_id}", { params: { path: { session_id: "session-1" } } });

describe("time left", () => {
  it("counts down every second from the last activity", async () => {
    useFakeClock();
    markActivity();
    const { result } = renderHook(() => useTimeLeft(TTL));
    expect(result.current).toBe(TTL);

    await advance(3_000);

    expect(result.current).toBe(TTL - 3_000);
  });

  it("starts again after an answer of the session", async () => {
    useFakeClock();
    markActivity();
    serveSession();
    await advance(60_000);

    await session();

    expect(timeLeft(TTL)).toBe(TTL);
  });

  it("does not start again after a session that is not found", async () => {
    useFakeClock();
    markActivity();
    server.use(http.get("/api/sessions/session-1", () => sessionGone()));
    await advance(60_000);

    await session();

    expect(timeLeft(TTL)).toBe(TTL - 60_000);
  });
});
