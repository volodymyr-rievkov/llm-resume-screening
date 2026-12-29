import { describe, expect, it } from "vitest";
import { formatMegabytes, formatNumber, formatTimeLeft, plural } from "./format";

const SECOND = 1_000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;

describe("formatNumber", () => {
  it.each([
    [7, "7"],
    [10_000, "10,000"],
  ])("groups %i as %s", (value, text) => {
    expect(formatNumber(value)).toBe(text);
  });
});

describe("plural", () => {
  it.each([
    [0, "0 hours"],
    [1, "1 hour"],
    [2, "2 hours"],
    [1_500, "1,500 hours"],
  ])("words %i as %s", (count, text) => {
    expect(plural(count, "hour")).toBe(text);
  });
});

describe("formatMegabytes", () => {
  it.each([
    [5_242_880, "5 MB"],
    [1_572_864, "1.5 MB"],
    [2_000_000, "1.9 MB"],
  ])("shows %i bytes as %s", (bytes, text) => {
    expect(formatMegabytes(bytes)).toBe(text);
  });
});

describe("formatTimeLeft", () => {
  it.each([
    [24 * HOUR, "24 h 0 min"],
    [24 * HOUR - MINUTE, "23 h 59 min"],
    [HOUR, "1 h 0 min"],
    [59 * MINUTE, "59 min"],
    [MINUTE, "1 min"],
    [59 * SECOND, "59 s"],
    [SECOND / 2, "1 s"],
    [0, "0 s"],
    [-SECOND, "0 s"],
  ])("shows %i ms as %s", (ms, text) => {
    expect(formatTimeLeft(ms)).toBe(text);
  });
});
