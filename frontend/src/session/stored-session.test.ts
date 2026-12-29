import { expect, it } from "vitest";
import { clearStoredSession, readStoredSession, storeSession } from "./stored-session";

it("keeps only the id of the session in localStorage", () => {
  expect(readStoredSession()).toBeNull();

  storeSession("session-9");

  expect(readStoredSession()).toBe("session-9");
  expect({ ...localStorage }).toEqual({ "resume-screening.session": "session-9" });

  clearStoredSession();

  expect(readStoredSession()).toBeNull();
});
