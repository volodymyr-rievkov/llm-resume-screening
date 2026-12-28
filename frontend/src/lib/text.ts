/** Lengths in code points, as the backend counts them. */
export function charCount(text: string): number {
  return [...text].length;
}

export function meaningfulCharCount(text: string): number {
  return charCount(text.replace(/\s/gu, ""));
}

export function shorten(text: string, max: number): string {
  return [...text].slice(0, max).join("");
}
