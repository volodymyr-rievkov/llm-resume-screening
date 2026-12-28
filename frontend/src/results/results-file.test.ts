import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { useFakeClock } from "@/test/clock";
import { captureDownloads } from "@/test/downloads";
import { server } from "@/test/server";
import { sessionGone } from "@/test/session-backend";
import { downloadResults, resultsFileName } from "./results-file";

// Local time on purpose: the name shows the clock of the user.
const now = new Date(2026, 0, 5, 7, 3);

describe("resultsFileName", () => {
  it.each([
    ["Senior Python Developer", "Senior_Python_Developer"],
    ["  C++ / C# (senior), 2nd!  ", "C_C_senior_2nd"],
    ["Розробник Python — київ", "Розробник_Python_київ"],
    ["", "vacancy"],
    ["!!!", "vacancy"],
  ])("names the vacancy %j as %s, with leading zeros in the local time", (name, part) => {
    expect(resultsFileName(name, now)).toBe(`${part}_results_2026-01-05_07-03.csv`);
  });
});

describe("downloadResults", () => {
  it("saves the CSV of the session under the name of the vacancy", async () => {
    useFakeClock();
    vi.setSystemTime(now);
    const files = captureDownloads();
    server.use(
      http.get(
        "/api/sessions/session-1/results.csv",
        () => new HttpResponse("Rank,Resume\n1,jane-doe.pdf", { headers: { "content-type": "text/csv" } }),
      ),
    );

    await expect(downloadResults("session-1", "Data engineer")).resolves.toBe(
      "Data_engineer_results_2026-01-05_07-03.csv",
    );

    expect(files.map((file) => file.name)).toEqual(["Data_engineer_results_2026-01-05_07-03.csv"]);
    await expect(files[0]?.blob.text()).resolves.toBe("Rank,Resume\n1,jane-doe.pdf");
  });

  it("saves nothing when the server refuses", async () => {
    const files = captureDownloads();
    server.use(http.get("/api/sessions/session-1/results.csv", () => sessionGone()));

    await expect(downloadResults("session-1", "")).rejects.toMatchObject({ code: "session_not_found" });

    expect(files).toEqual([]);
  });
});
