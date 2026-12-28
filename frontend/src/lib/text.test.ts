import { describe, expect, it } from "vitest";
import { charCount, meaningfulCharCount, shorten } from "./text";

describe("text", () => {
  it.each([
    ["", 0],
    ["abc", 3],
    ["a b\n", 4],
    ["👍🚀", 2],
  ])("counts the code points of %j", (text, count) => {
    expect(charCount(text)).toBe(count);
  });

  it.each([
    ["", 0],
    [" \n\t\u00a0", 0],
    ["a b\nc", 3],
    [" 👍 🚀 ", 2],
  ])("does not count whitespace in %j", (text, count) => {
    expect(meaningfulCharCount(text)).toBe(count);
  });

  it.each([
    ["abcdef", 3, "abc"],
    ["ab", 3, "ab"],
    ["a👍🚀b", 2, "a👍"],
    ["a👍", 0, ""],
  ])("shortens %j to %i code points", (text, max, expected) => {
    expect(shorten(text, max)).toBe(expected);
  });
});
