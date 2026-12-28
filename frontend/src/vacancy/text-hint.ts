import type { Config } from "@/api/types";
import { plural } from "@/lib/format";
import { charCount, meaningfulCharCount } from "@/lib/text";

/** Why the text cannot be extracted yet, or null. */
export function textHint(text: string, { min_text_chars, max_text_chars }: Config) {
  const excess = charCount(text) - max_text_chars;
  if (excess > 0) {
    return {
      over: true,
      message: `The text is ${plural(excess, "character")} over the limit. Shorten it to continue.`,
    };
  }
  if (!text.trim()) return { over: false, message: "Paste the text or upload a file to continue." };
  const missing = min_text_chars - meaningfulCharCount(text);
  if (missing <= 0) return null;
  return { over: false, message: `The text is too short. Add at least ${plural(missing, "character")}.` };
}
