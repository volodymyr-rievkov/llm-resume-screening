import { HttpResponse, http } from "msw";
import { buildFileText } from "./factories";
import { server } from "./server";

/** Answers the reading of a file; returns the method and path of every call. */
export function serveFileText(answer: () => Response | Promise<Response> = () => HttpResponse.json(buildFileText())) {
  const calls: string[] = [];
  server.use(
    http.post("/api/files/text", ({ request }) => {
      calls.push(`${request.method} ${new URL(request.url).pathname}`);
      return answer();
    }),
  );
  return calls;
}
