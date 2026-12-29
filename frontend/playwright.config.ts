import { defineConfig, devices } from "@playwright/test";

// Fixed and not the ports of the app: the tests never meet a running one.
const BACKEND_PORT = 8010;
const FRONTEND_PORT = 5183;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;
const FRONTEND_URL = `http://127.0.0.1:${FRONTEND_PORT}`;

/** See specs/resume-screening-prototype/ui.md section 11.11. */
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 30_000,
  // Ends a hanging run while the report can still be written.
  globalTimeout: process.env.CI ? 120_000 : 0,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: FRONTEND_URL, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: devices["Desktop Chrome"] }],
  webServer: [
    {
      command: `uv run python frontend/e2e/fake_backend.py ${BACKEND_PORT}`,
      cwd: "..",
      url: `${BACKEND_URL}/api/health`,
      reuseExistingServer: false,
    },
    {
      command: `npx vite build && npx vite preview --port ${FRONTEND_PORT}`,
      env: { BACKEND_URL },
      url: FRONTEND_URL,
      reuseExistingServer: false,
    },
  ],
});
