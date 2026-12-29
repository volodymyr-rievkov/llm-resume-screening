import { describe, expect, it } from "vitest";
import { ApiError, toApiError } from "./errors";

const UNEXPECTED = "The server gave an unexpected answer. Check that the backend is running.";

describe("toApiError", () => {
  it("takes the code and message of the backend", () => {
    const error = toApiError(409, { detail: { code: "no_vacancy", message: "Add a vacancy first." } });

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toBeInstanceOf(Error);
    expect(error).toMatchObject({ code: "no_vacancy", message: "Add a vacancy first.", status: 409 });
  });

  it.each([
    ["a validation error", 422, { detail: [{ loc: ["body"], msg: "Field required", type: "missing" }] }],
    ["a detail string", 404, { detail: "Not Found" }],
    ["a detail without a message", 500, { detail: { code: "broken" } }],
    ["a detail without a code", 500, { detail: { message: "broken" } }],
    ["a null detail", 500, { detail: null }],
    ["a proxy error page", 502, "<html>Bad Gateway</html>"],
    ["an empty body", 500, undefined],
    ["a null body", 500, null],
  ])("reports %s as unexpected", (_case, status, body) => {
    expect(toApiError(status, body)).toMatchObject({ code: "unexpected", message: UNEXPECTED, status });
  });

  it("reports a rejected fetch as a network error", () => {
    expect(toApiError(null)).toMatchObject({
      code: "network",
      message: "Cannot reach the server. Check that the backend is running.",
      status: null,
    });
  });
});
