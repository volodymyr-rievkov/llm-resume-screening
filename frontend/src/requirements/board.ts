import type { Category, CategoryConfig, Config, Requirement, RequirementsOrder } from "@/api/types";

/** The columns of the step, each in the order of its cards; see specs/resume-screening-prototype/ui.md section 11.6. */
export type Board = Record<Category, Requirement[]>;

export const CATEGORIES: readonly Category[] = ["critical", "must_have", "nice_to_have"];

function perCategory<T>(value: (category: Category) => T): Record<Category, T> {
  return { critical: value("critical"), must_have: value("must_have"), nice_to_have: value("nice_to_have") };
}

/** The cards of all columns as one list. */
export const toItems = (board: Board): Requirement[] => CATEGORIES.flatMap((category) => board[category]);

const includedIds = (board: Board) => new Set(toItems(board).flatMap((card) => (card.included ? [card.id] : [])));

/** The config has every category, though its generated type does not say so. */
export function categoryConfig(categories: Config["categories"], category: Category): CategoryConfig {
  return categories[category] as CategoryConfig;
}

export function toBoard(items: Requirement[]): Board {
  return perCategory((category) => items.filter((item) => item.category === category));
}

/** The column of a card, or of a place that is a column itself. */
export function columnOf(board: Board, place: number | string): Category {
  const holds = (category: Category) => category === place || board[category].some((card) => card.id === place);
  return CATEGORIES.find(holds) as Category;
}

/** `index` is the place in the target column without the card. */
export function moveCard(board: Board, id: number, to: Category, index: number): Board {
  const card = toItems(board).find((item) => item.id === id);
  if (!card) return board;
  const moved = perCategory((category) => board[category].filter((item) => item.id !== id));
  moved[to] = moved[to].toSpliced(index, 0, { ...card, category: to });
  return moved;
}

export function withIncluded(board: Board, categories: Config["categories"]): Board {
  return perCategory((category) => {
    const { limit } = categoryConfig(categories, category);
    return board[category].map((card, index) => ({ ...card, included: index < limit }));
  });
}

export function toOrder(board: Board): RequirementsOrder {
  return perCategory((category) => board[category].map((card) => card.id));
}

export function newlyIncluded(before: Board, after: Board): Requirement[] {
  const was = includedIds(before);
  return toItems(after).filter((card) => card.included && !was.has(card.id));
}

/** The card that was included, still exists and no longer is. */
export function pushedOut(before: Board, after: Board): Requirement | undefined {
  const was = includedIds(before);
  return toItems(after).find((card) => !card.included && was.has(card.id));
}
