import { describe, expect, it, vi } from "vitest";
import { buildVacancyDraft } from "@/test/factories";
import { readVacancyDraft, removeVacancyDraft, writeVacancyDraft } from "./vacancy-draft-storage";

const KEY = "resume-screening.vacancy-draft.session-1";

describe("vacancy draft storage", () => {
  it.each([
    ["without a file", buildVacancyDraft()],
    ["with a file", buildVacancyDraft({ file: { name: "vacancy.txt", text: "Text of the file" } })],
    ["that was emptied", buildVacancyDraft({ name: "", text: "" })],
  ])("keeps a draft %s in the session storage", (_case, draft) => {
    writeVacancyDraft("session-1", draft);

    expect(JSON.parse(sessionStorage.getItem(KEY) ?? "null")).toEqual(draft);
    expect(readVacancyDraft("session-1")).toEqual(draft);
    expect(localStorage.length).toBe(0);
  });

  it("does not read the draft of another session", () => {
    writeVacancyDraft("session-2", buildVacancyDraft());

    expect(readVacancyDraft("session-1")).toBeNull();
  });

  it("removes a draft", () => {
    writeVacancyDraft("session-1", buildVacancyDraft());

    removeVacancyDraft("session-1");

    expect(sessionStorage.getItem(KEY)).toBeNull();
  });

  it.each([
    ["not JSON", "{"],
    ["null", "null"],
    ["not an object", "7"],
    ["without a name", JSON.stringify({ text: "a", file: null })],
    ["without a text", JSON.stringify({ name: "a", file: null })],
    ["without a file", JSON.stringify({ name: "a", text: "b" })],
    ["with a broken file", JSON.stringify({ name: "a", text: "b", file: { name: "c" } })],
  ])("ignores content that is %s", (_case, content) => {
    sessionStorage.setItem(KEY, content);

    expect(readVacancyDraft("session-1")).toBeNull();
  });

  it.each([
    ["getItem", () => expect(readVacancyDraft("session-1")).toBeNull()],
    ["setItem", () => writeVacancyDraft("session-1", buildVacancyDraft())],
    ["removeItem", () => removeVacancyDraft("session-1")],
  ] as const)("ignores a storage whose %s fails", (method, call) => {
    const failing = vi.spyOn(Storage.prototype, method).mockImplementation(() => {
      throw new DOMException("Full", "QuotaExceededError");
    });

    expect(call).not.toThrow();
    expect(failing).toHaveBeenCalled();
  });
});
