import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { buildVacancyDraft } from "@/test/factories";
import { DraftsProvider, isStopped, useEndDrafts, useUploadStore, useVacancyDraft } from "./drafts";
import { readVacancyDraft, writeVacancyDraft } from "./vacancy-draft-storage";

function renderDrafts({ strict = false } = {}) {
  const props = { expired: false };
  const view = renderHook(() => ({ ...useVacancyDraft(), end: useEndDrafts() }), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <DraftsProvider sessionId="session-1" expired={props.expired}>
        {children}
      </DraftsProvider>
    ),
    reactStrictMode: strict,
  });
  const expire = () => {
    props.expired = true;
    view.rerender();
  };
  return { ...view, expire };
}

const stored = () => readVacancyDraft("session-1");
const leavePage = () => window.dispatchEvent(new Event("pagehide"));
const pass = (ms: number) => act(() => vi.advanceTimersByTime(ms));

describe("DraftsProvider", () => {
  it("has no draft at first", () => {
    const { result } = renderDrafts();

    expect(result.current.draft).toBeNull();
  });

  it.each([false, true])("starts with the stored draft (strict: %s)", (strict) => {
    const draft = buildVacancyDraft();
    writeVacancyDraft("session-1", draft);

    const { result } = renderDrafts({ strict });

    expect(result.current.draft).toEqual(draft);
  });

  it("writes a draft 300 ms after the last edit", () => {
    vi.useFakeTimers();
    const { result } = renderDrafts();
    const last = buildVacancyDraft({ text: "Second edit" });

    act(() => result.current.setDraft(buildVacancyDraft({ text: "First edit" })));
    pass(200);
    act(() => result.current.setDraft(last));
    pass(299);
    expect(stored()).toBeNull();
    pass(1);

    expect(stored()).toEqual(last);
  });

  it("writes a draft when the page is left", () => {
    vi.useFakeTimers();
    const { result } = renderDrafts();
    const draft = buildVacancyDraft();
    act(() => result.current.setDraft(draft));

    leavePage();

    expect(stored()).toEqual(draft);
  });

  it("writes nothing when the page is left without a draft", () => {
    const write = vi.spyOn(Storage.prototype, "setItem");
    renderDrafts();

    leavePage();

    expect(write).not.toHaveBeenCalled();
  });

  it("stops listening when it is unmounted", () => {
    const { result, unmount } = renderDrafts();
    act(() => result.current.setDraft(buildVacancyDraft()));
    unmount();
    const write = vi.spyOn(Storage.prototype, "setItem");

    leavePage();

    expect(write).not.toHaveBeenCalled();
  });

  it("keeps a change that is made from the draft of the moment", () => {
    const { result } = renderDrafts();
    act(() => result.current.setDraft(buildVacancyDraft({ name: "Old" })));

    act(() => result.current.setDraft((draft) => draft && { ...draft, name: "New" }));

    expect(result.current.draft?.name).toBe("New");
  });

  it("removes a dropped draft at once, and no pending write brings it back", () => {
    vi.useFakeTimers();
    writeVacancyDraft("session-1", buildVacancyDraft());
    const { result } = renderDrafts();
    act(() => result.current.setDraft(buildVacancyDraft({ text: "Edited again" })));

    act(() => result.current.setDraft(null));

    expect(result.current.draft).toBeNull();
    expect(stored()).toBeNull();
    pass(300);
    leavePage();
    expect(stored()).toBeNull();
  });

  it.each([
    ["is ended", (drafts: ReturnType<typeof renderDrafts>) => act(() => drafts.result.current.end())],
    ["expires", (drafts: ReturnType<typeof renderDrafts>) => act(() => drafts.expire())],
  ])("stores nothing more once the session %s", (_case, leave) => {
    vi.useFakeTimers();
    writeVacancyDraft("session-1", buildVacancyDraft());
    const drafts = renderDrafts();
    act(() => drafts.result.current.setDraft(buildVacancyDraft({ text: "Pending" })));

    leave(drafts);

    expect(stored()).toBeNull();
    pass(300);
    act(() => drafts.result.current.setDraft(buildVacancyDraft({ text: "Later" })));
    pass(300);
    leavePage();
    expect(stored()).toBeNull();
  });

  it("cannot be used outside the provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});

    expect(() => renderHook(useVacancyDraft)).toThrow("needs a DraftsProvider");
  });
});

describe("the upload queue", () => {
  function renderStore({ strict = false } = {}) {
    const props = { expired: false };
    const view = renderHook(() => ({ ...useUploadStore(), end: useEndDrafts() }), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <DraftsProvider sessionId="session-1" expired={props.expired}>
          {children}
        </DraftsProvider>
      ),
      reactStrictMode: strict,
    });
    const expire = () => {
      props.expired = true;
      view.rerender();
    };
    return { ...view, expire };
  }

  it.each([false, true])("runs while the session is open (strict: %s)", (strict) => {
    const { result } = renderStore({ strict });

    expect(result.current.files).toEqual([]);
    expect(isStopped(result.current.queue)).toBe(false);
  });

  it.each([
    ["the drafts are ended", (view: ReturnType<typeof renderStore>) => act(() => view.result.current.end())],
    ["the session expires", (view: ReturnType<typeof renderStore>) => view.expire()],
    ["the session is left", (view: ReturnType<typeof renderStore>) => view.unmount()],
  ])("stops when %s", (_case, leave) => {
    const view = renderStore();
    const { queue } = view.result.current;

    leave(view);

    expect(isStopped(queue)).toBe(true);
  });
});
