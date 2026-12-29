import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";
import { DEV_SERVER_VARIABLES, devServer } from "./dev-server.ts";

const repositoryRoot = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: devServer(loadEnv(mode, repositoryRoot, DEV_SERVER_VARIABLES)),
  test: {
    environment: "jsdom",
    globals: false,
    // Page tests act like a user and take seconds on a busy machine.
    testTimeout: 15_000,
    setupFiles: ["src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "dev-server.test.ts"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}", "dev-server.ts"],
      exclude: ["src/main.tsx", "src/api/schema.d.ts", "src/components/ui/**", "src/test/**", "src/**/*.test.{ts,tsx}"],
    },
  },
}));
