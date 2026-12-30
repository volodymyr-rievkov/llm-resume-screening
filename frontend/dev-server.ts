import type { ServerOptions } from "vite";

/** The names read from the shared `.env`; see docs/specs/resume-screening-prototype/core.md section 3.2. */
export const DEV_SERVER_VARIABLES = ["BACKEND_URL", "FRONTEND_PORT"];

/** The address of the frontend's server and the backend it passes `/api` on to. */
export function devServer(env: Record<string, string>): ServerOptions {
  return {
    host: "127.0.0.1",
    port: Number(env.FRONTEND_PORT || 5173),
    strictPort: true,
    proxy: { "/api": env.BACKEND_URL || "http://127.0.0.1:8000" },
  };
}
