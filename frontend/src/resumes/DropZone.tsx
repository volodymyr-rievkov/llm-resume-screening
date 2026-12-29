import { useRef } from "react";
import type { Config } from "@/api/types";
import { formatMegabytes, formatNumber } from "@/lib/format";
import { formatExtensions } from "@/lib/read-file";
import { useFileDrop } from "@/lib/use-file-drop";

/** A button that opens the file dialog and takes dropped files. */
export function DropZone({ config, onFiles }: { config: Config; onFiles: (files: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const { over, handlers } = useFileDrop(onFiles);
  const colours = over
    ? "border-accent bg-accent-soft"
    : "border-line-strong bg-surface hover:border-accent hover:bg-accent-soft";

  return (
    <>
      <button
        type="button"
        data-focus-fallback
        className={`w-full rounded-xl border-[1.5px] border-dashed px-5 py-8.5 text-center ${colours}`}
        onClick={() => input.current?.click()}
        {...handlers}
      >
        <strong className="block text-base font-semibold">Drop files here or choose them</strong>
        <span className="text-[13px] text-muted">
          {formatExtensions(config.file_extensions)}, up to {formatMegabytes(config.max_file_bytes)} and{" "}
          {formatNumber(config.max_text_chars)} characters each
        </span>
      </button>
      <input
        ref={input}
        type="file"
        multiple
        aria-label="Resume files"
        className="hidden"
        accept={config.file_extensions.join(",")}
        onChange={(event) => {
          onFiles(Array.from(event.target.files as FileList));
          // The same files can then be chosen again.
          event.target.value = "";
        }}
      />
    </>
  );
}
