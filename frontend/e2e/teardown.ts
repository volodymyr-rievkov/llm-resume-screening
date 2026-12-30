import { execSync } from "node:child_process";

/** On Windows Playwright ends only the Docker client, so the container is removed here. */
export default function removeBackend() {
  execSync("docker rm -f resume-screening-e2e", { stdio: "ignore" });
}
