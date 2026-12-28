import { toast } from "sonner";
import { client, request } from "@/api/client";
import { useResults, useSession, useVacancy } from "@/api/queries";
import { showError } from "@/lib/show-error";

const pad = (value: number) => String(value).padStart(2, "0");

/** The name of a downloaded results file, with the local time of `now`. */
export function resultsFileName(vacancyName: string, now: Date): string {
  const name = vacancyName.replace(/[^\p{L}\p{Nd}]+/gu, "_").replace(/^_|_$/g, "") || "vacancy";
  const date = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  return `${name}_results_${date}_${pad(now.getHours())}-${pad(now.getMinutes())}.csv`;
}

/** Saves the results of the session as a file and returns its name. */
export async function downloadResults(sessionId: string, vacancyName: string): Promise<string> {
  const blob = await request(
    client.GET("/api/sessions/{session_id}/results.csv", {
      params: { path: { session_id: sessionId } },
      parseAs: "blob",
    }),
  );
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob as Blob);
  link.download = resultsFileName(vacancyName, new Date());
  link.click();
  URL.revokeObjectURL(link.href);
  return link.download;
}

/** The download of the results; `available` once a candidate is evaluated. */
export function useResultsDownload(sessionId: string) {
  const results = useResults(sessionId);
  const session = useSession(sessionId);
  const vacancy = useVacancy(sessionId, session.data?.has_vacancy ?? false);
  return {
    available: (results.data?.evaluated.length ?? 0) > 0,
    download: () =>
      downloadResults(sessionId, vacancy.data?.name ?? "").then((name) => toast(`Downloaded ${name}`), showError),
  };
}
