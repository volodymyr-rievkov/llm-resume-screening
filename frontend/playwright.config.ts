import { defineConfig, devices } from "@playwright/test";

// Fixed and not the ports of the app: the tests never meet a running one.
const BACKEND_PORT = 8010;
const LLM_PORT = 8011;
const FRONTEND_PORT = 5183;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;
const FRONTEND_URL = `http://127.0.0.1:${FRONTEND_PORT}`;
// On Linux the container comes in through Docker's bridge, not through the loopback address.
const LLM_HOST = process.platform === "linux" ? "0.0.0.0" : "127.0.0.1";
const LLM_URL_IN_CONTAINER = `http://host.docker.internal:${LLM_PORT}`;

const RUN_BACKEND = [
  "docker run --rm --name resume-screening-e2e",
  "--add-host host.docker.internal:host-gateway",
  `-p 127.0.0.1:${BACKEND_PORT}:8000`,
  `-e EXTRACTION_LLM_BASE_URL=${LLM_URL_IN_CONTAINER}`,
  `-e EVALUATION_LLM_BASE_URL=${LLM_URL_IN_CONTAINER}`,
  "-e EXTRACTION_LLM_API_KEY=unused",
  "-e EVALUATION_LLM_API_KEY=unused",
  "resume-screening-e2e",
].join(" ");

/** See docs/specs/resume-screening-prototype/ui.md section 11.11. */
export default defineConfig({
  testDir: "e2e",
  globalTeardown: "./e2e/teardown.ts",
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
      command: `node e2e/fake-llm.ts ${LLM_PORT} ${LLM_HOST}`,
      url: `http://127.0.0.1:${LLM_PORT}`,
      reuseExistingServer: false,
    },
    {
      command: RUN_BACKEND,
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
