import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { buildConfig, buildFileText } from "@/test/factories";
import { serveFileText } from "@/test/file-backend";
import { server } from "@/test/server";
import { FileProblem, formatExtensions, readFileText } from "./read-file";

const LIMITS = buildConfig({ file_extensions: [".md", ".txt"], max_file_bytes: 3 * 1_048_576 });
const fileOf = (name: string, size = 10) => new File([new Uint8Array(size)], name);
const problem = (message: string, known = true) => ({ name: "Error", message, known });

describe("formatExtensions", () => {
  it("lists the extensions in capitals without the dot", () => {
    expect(formatExtensions([".md", ".txt"])).toBe("MD, TXT");
  });
});

describe("readFileText", () => {
  it.each(["vacancy.txt", "VACANCY.Md"])("returns the text the server reads from %s", async (name) => {
    const answer = buildFileText();
    serveFileText(() => HttpResponse.json(answer));

    await expect(readFileText(fileOf(name), LIMITS)).resolves.toBe(answer.text);
  });

  it("accepts a file of exactly the maximum size", async () => {
    serveFileText();

    await expect(readFileText(fileOf("a.txt", LIMITS.max_file_bytes), LIMITS)).resolves.toBeTruthy();
  });

  // No handler: a request would fail these tests.
  it.each([
    ["an unsupported extension", fileOf("a.rtf"), "Format not supported"],
    ["a name without extension", fileOf("txt"), "Format not supported"],
    ["a file over the maximum size", fileOf("a.txt", LIMITS.max_file_bytes + 1), "Larger than 3 MB"],
  ])("refuses %s without sending it", async (_case, file, reason) => {
    const failure = readFileText(file, LIMITS);

    await expect(failure).rejects.toBeInstanceOf(FileProblem);
    await expect(failure).rejects.toMatchObject(problem(reason));
  });

  it("says that no text was found", async () => {
    serveFileText(() =>
      HttpResponse.json({ detail: { code: "text_too_short", message: "Too short." } }, { status: 422 }),
    );

    await expect(readFileText(fileOf("a.txt"), LIMITS)).rejects.toMatchObject(problem("No text found"));
  });

  it("passes on the server's message for any other refusal", async () => {
    serveFileText(() =>
      HttpResponse.json({ detail: { code: "unreadable_file", message: "The file is damaged." } }, { status: 422 }),
    );

    await expect(readFileText(fileOf("a.txt"), LIMITS)).rejects.toMatchObject(problem("The file is damaged.", false));
  });

  it("passes on a network error", async () => {
    server.use(http.post("/api/files/text", () => HttpResponse.error()));

    await expect(readFileText(fileOf("a.txt"), LIMITS)).rejects.toMatchObject(
      problem("Cannot reach the server. Check that the backend is running.", false),
    );
  });
});
