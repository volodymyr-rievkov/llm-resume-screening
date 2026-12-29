import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildConfig, buildFileText, buildSession } from "@/test/factories";
import { server } from "@/test/server";
import { client, fileUpload, onSessionNotFound, onSessionResponse, request } from "./client";

const session = () => client.GET("/api/sessions/{session_id}", { params: { path: { session_id: "session-1" } } });
const answer = (status: number) =>
  http.get("/api/sessions/session-1", () =>
    status === 200
      ? HttpResponse.json(buildSession())
      : HttpResponse.json({ detail: { code: "some_code", message: "Some message." } }, { status }),
  );

describe("request", () => {
  it("returns the data of an answer", async () => {
    const config = buildConfig();
    server.use(http.get("/api/config", () => HttpResponse.json(config)));

    await expect(request(client.GET("/api/config"))).resolves.toEqual(config);
  });

  it("throws the error of an error answer", async () => {
    server.use(answer(409));

    await expect(request(session())).rejects.toMatchObject({ code: "some_code", status: 409 });
  });

  it("throws a network error when fetch is rejected", async () => {
    server.use(http.get("/api/config", () => HttpResponse.error()));

    await expect(request(client.GET("/api/config"))).rejects.toMatchObject({ code: "network", status: null });
  });

  it("throws an unexpected error for a successful answer that is not JSON", async () => {
    server.use(http.get("/api/config", () => HttpResponse.html("<html></html>")));

    await expect(request(client.GET("/api/config"))).rejects.toMatchObject({ code: "unexpected" });
  });
});

describe("onSessionResponse", () => {
  let stop = () => {};

  afterEach(() => stop());

  it.each([200, 409])("calls back for a %i answer of a session path", async (status) => {
    const callback = vi.fn();
    stop = onSessionResponse(callback);
    server.use(answer(status));

    await session();

    expect(callback).toHaveBeenCalledOnce();
  });

  // The proxy answers 5xx while the backend is down.
  it.each([404, 500, 502])("does not call back for a %i answer", async (status) => {
    const callback = vi.fn();
    stop = onSessionResponse(callback);
    server.use(answer(status));

    await session();

    expect(callback).not.toHaveBeenCalled();
  });

  it("does not call back for a path without a session", async () => {
    const callback = vi.fn();
    stop = onSessionResponse(callback);
    server.use(http.get("/api/config", () => HttpResponse.json(buildConfig())));

    await client.GET("/api/config");

    expect(callback).not.toHaveBeenCalled();
  });

  it("stops calling back after it is stopped", async () => {
    const callback = vi.fn();
    onSessionResponse(callback)();
    server.use(answer(200));

    await session();

    expect(callback).not.toHaveBeenCalled();
  });
});

describe("onSessionNotFound", () => {
  let stop = () => {};

  afterEach(() => stop());

  const gone = (code: string) =>
    http.get("/api/sessions/session-1", () =>
      HttpResponse.json({ detail: { code, message: "Some message." } }, { status: 404 }),
    );

  it("calls back with the id of a session that is not found", async () => {
    const callback = vi.fn();
    stop = onSessionNotFound(callback);
    server.use(gone("session_not_found"));

    await expect(request(session())).rejects.toMatchObject({ code: "session_not_found" });

    expect(callback).toHaveBeenCalledExactlyOnceWith("session-1");
  });

  it.each([
    ["another missing thing", gone("requirement_not_found")],
    ["an answer that is not JSON", http.get("/api/sessions/session-1", () => new HttpResponse("no", { status: 404 }))],
    ["a successful answer", answer(200)],
    ["a conflict", answer(409)],
  ])("does not call back for %s", async (_case, handler) => {
    const callback = vi.fn();
    stop = onSessionNotFound(callback);
    server.use(handler);

    await session();

    expect(callback).not.toHaveBeenCalled();
  });

  it("stops calling back after it is stopped", async () => {
    const callback = vi.fn();
    onSessionNotFound(callback)();
    server.use(gone("session_not_found"));

    await session();

    expect(callback).not.toHaveBeenCalled();
  });
});

describe("fileUpload", () => {
  const file = new File(["resume text"], "resume.txt", { type: "text/plain" });

  it("serializes the file into FormData", () => {
    const body = fileUpload(file).bodySerializer();

    expect(body).toBeInstanceOf(FormData);
    expect(body.get("file")).toBe(file);
  });

  // jsdom's FormData reaches MSW without the file name and bytes, so the file is checked above.
  it("sends a multipart POST without a Content-Type of its own", async () => {
    let contentType: string | null = null;
    server.use(
      http.post("/api/files/text", ({ request: received }) => {
        contentType = received.headers.get("content-type");
        return HttpResponse.json(buildFileText());
      }),
    );

    await request(client.POST("/api/files/text", fileUpload(file)));

    expect(contentType).toMatch(/^multipart\/form-data; boundary=/);
  });
});
