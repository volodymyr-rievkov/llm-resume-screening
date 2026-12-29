import { createEvent, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useFileDrop, useIgnoreStrayFiles } from "./use-file-drop";

const onFiles = vi.fn();

function Page() {
  useIgnoreStrayFiles();
  const { handlers } = useFileDrop(onFiles);
  return (
    <>
      <p>Beside</p>
      <div {...handlers}>Area</div>
    </>
  );
}

/** Sends a drag event with `types` to `target`; returns whether it was cancelled, and its data. */
function send(kind: "dragOver" | "drop", target: Element, types = ["Files"]) {
  const event = createEvent[kind](target, { dataTransfer: { types, files: [], dropEffect: "copy" } });
  fireEvent(target, event);
  return { cancelled: event.defaultPrevented, effect: (event as DragEvent).dataTransfer?.dropEffect };
}

describe("useIgnoreStrayFiles", () => {
  it.each(["dragOver", "drop"] as const)("cancels a %s of files beside the drop area", (kind) => {
    render(<Page />);

    expect(send(kind, screen.getByText("Beside"))).toEqual({ cancelled: true, effect: "none" });
    expect(onFiles).not.toHaveBeenCalled();
  });

  it("leaves the files on a drop area to it", () => {
    render(<Page />);

    expect(send("dragOver", screen.getByText("Area")).effect).toBe("copy");
    expect(send("drop", screen.getByText("Area")).effect).toBe("copy");
    expect(onFiles).toHaveBeenCalledOnce();
  });

  it("leaves dragged text alone", () => {
    render(<Page />);

    expect(send("drop", screen.getByText("Beside"), ["text/plain"]).cancelled).toBe(false);
  });

  it("ends with the page", () => {
    render(<Page />).unmount();

    expect(send("drop", document.body).cancelled).toBe(false);
  });
});
