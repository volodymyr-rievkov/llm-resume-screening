import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseEnv } from "node:util";
import { describe, expect, it } from "vitest";
import { devServer } from "./dev-server";

const DEFAULTS = {
  host: "127.0.0.1",
  port: 5173,
  strictPort: true,
  proxy: { "/api": "http://127.0.0.1:8000" },
};

describe("devServer", () => {
  it.each([
    ["nothing is set", {}],
    ["the values are empty", { BACKEND_URL: "", FRONTEND_PORT: "" }],
  ])("uses the defaults when %s", (_case, env) => {
    expect(devServer(env)).toEqual(DEFAULTS);
  });

  it("takes the backend and its own port from the environment", () => {
    const env = { BACKEND_URL: "http://127.0.0.1:8011", FRONTEND_PORT: "5184" };
    expect(devServer(env)).toEqual({ ...DEFAULTS, port: 5184, proxy: { "/api": env.BACKEND_URL } });
  });

  it("has its two variables with the same defaults in .env.example", () => {
    const example = readFileSync(join(import.meta.dirname, "../.env.example"), "utf-8");
    const env = parseEnv(example.split("# === Frontend ===")[1] ?? "") as Record<string, string>;
    expect(Object.keys(env).sort()).toEqual(["BACKEND_URL", "FRONTEND_PORT"]);
    expect(devServer(env)).toEqual(DEFAULTS);
  });
});
