import { describe, expect, it } from "vitest";
import type { Category, Requirement } from "@/api/types";
import { buildCategoryConfig, buildRequirement } from "@/test/factories";
import {
  type Board,
  CATEGORIES,
  columnOf,
  moveCard,
  newlyIncluded,
  pushedOut,
  toBoard,
  toItems,
  toOrder,
  withIncluded,
} from "./board";

const card = (id: number, category: Category, included = true) => buildRequirement({ id, category, included });
const categories = {
  critical: buildCategoryConfig({ limit: 2 }),
  must_have: buildCategoryConfig({ limit: 3 }),
  nice_to_have: buildCategoryConfig({ limit: 1 }),
};
const ids = (cards: Requirement[]) => cards.map((item) => item.id);
/** Critical 1, 2 and 3 (below the line), Must have 4, nothing nice to have. */
const board = (): Board =>
  toBoard([card(1, "critical"), card(4, "must_have"), card(2, "critical"), card(3, "critical", false)]);
const without = (id: number) => toBoard(CATEGORIES.flatMap((category) => board()[category]).filter((c) => c.id !== id));

describe("toBoard", () => {
  it("splits the list by category and keeps its order", () => {
    expect(toOrder(board())).toEqual({ critical: [1, 2, 3], must_have: [4], nice_to_have: [] });
  });

  it("has every column for an empty list", () => {
    expect(toBoard([])).toEqual({ critical: [], must_have: [], nice_to_have: [] });
  });
});

describe("toItems", () => {
  it("lists the cards column by column", () => {
    expect(ids(toItems(board()))).toEqual([1, 2, 3, 4]);
  });
});

describe("columnOf", () => {
  it.each([
    ["a column", "nice_to_have", "nice_to_have"],
    ["a card", 4, "must_have"],
    ["a card below the line", 3, "critical"],
  ] as const)("finds the column of %s", (_case, id, column) => {
    expect(columnOf(board(), id)).toBe(column);
  });
});

describe("moveCard", () => {
  it.each([
    ["down in its column", 1, "critical", 2, { critical: [2, 3, 1], must_have: [4] }],
    ["up in its column", 3, "critical", 0, { critical: [3, 1, 2], must_have: [4] }],
    ["to the start of another column", 2, "must_have", 0, { critical: [1, 3], must_have: [2, 4] }],
    ["to the end of another column", 2, "must_have", 1, { critical: [1, 3], must_have: [4, 2] }],
    ["to an empty column", 4, "nice_to_have", 0, { critical: [1, 2, 3], must_have: [], nice_to_have: [4] }],
  ] as const)("moves a card %s", (_case, id, to, index, order) => {
    const before = board();

    const after = moveCard(before, id, to, index);

    expect(toOrder(after)).toEqual({ nice_to_have: [], ...order });
    expect(after[to][index]?.category).toBe(to);
    expect(before).toEqual(board());
  });

  it("leaves the board for a card it does not have", () => {
    expect(moveCard(board(), 99, "critical", 0)).toEqual(board());
  });
});

describe("withIncluded", () => {
  it("includes the cards up to the limit of their column", () => {
    const moved = withIncluded(moveCard(board(), 3, "critical", 0), categories);

    expect(moved.critical.map((item) => item.included)).toEqual([true, true, false]);
    expect(ids(moved.critical)).toEqual([3, 1, 2]);
  });

  it("includes every card of a column that just reaches its limit", () => {
    const full = toBoard([card(1, "critical", false), card(2, "critical", false)]);

    expect(withIncluded(full, categories).critical.map((item) => item.included)).toEqual([true, true]);
  });
});

describe("newlyIncluded", () => {
  it("is empty when nothing changes", () => {
    expect(newlyIncluded(board(), board())).toEqual([]);
  });

  it("has the card a deletion promotes", () => {
    expect(ids(newlyIncluded(board(), withIncluded(without(1), categories)))).toEqual([3]);
  });

  it("has a card that was not there before and is included", () => {
    expect(ids(newlyIncluded(without(4), board()))).toEqual([4]);
  });

  it("does not have a card that only changes its column", () => {
    expect(newlyIncluded(board(), withIncluded(moveCard(board(), 4, "nice_to_have", 0), categories))).toEqual([]);
  });
});

describe("pushedOut", () => {
  it("is the card that was included and no longer is", () => {
    const after = withIncluded(moveCard(board(), 4, "critical", 0), categories);

    expect(pushedOut(board(), after)?.id).toBe(2);
  });

  it("is not a card that was below the line before", () => {
    expect(pushedOut(board(), board())).toBeUndefined();
  });

  it("is not a deleted card", () => {
    expect(pushedOut(board(), withIncluded(without(1), categories))).toBeUndefined();
  });
});
