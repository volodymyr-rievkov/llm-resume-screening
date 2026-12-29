import { useDroppable } from "@dnd-kit/core";
import { SortableContext, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { type ReactNode, useId } from "react";
import type { Category, CategoryConfig, Requirement } from "@/api/types";

const share = (weight: number) => `${Math.round(weight * 100)}%`;

const COLUMNS: Record<Category, { title: string; accent: string; explain: (weight: number) => string }> = {
  critical: {
    title: "Critical",
    accent: "border-cat-critical",
    explain: (weight) => `Decides the candidate's group and makes up ${share(weight)} of the score.`,
  },
  must_have: {
    title: "Must have",
    accent: "border-cat-must",
    explain: (weight) => `Expected skills, ${share(weight)} of the score.`,
  },
  nice_to_have: {
    title: "Nice to have",
    accent: "border-cat-nice",
    explain: (weight) => `A bonus, ${share(weight)} of the score.`,
  },
};

export const columnTitle = (category: Category) => COLUMNS[category].title;

interface ColumnProps {
  category: Category;
  config: CategoryConfig;
  cards: Requirement[];
  /** The dragged card is in this column. */
  target: boolean;
  renderCard: (card: Requirement) => ReactNode;
  onAdd: () => void;
}

type ListProps = Pick<ColumnProps, "category" | "cards" | "target" | "renderCard"> & { limit: number };

/** The place cards are dropped to, also when it is empty. */
function CardList({ category, cards, limit, target, renderCard }: ListProps) {
  const { setNodeRef } = useDroppable({ id: category });
  const look = target ? "bg-accent-soft outline-1 outline-offset-3 outline-accent outline-dashed" : "";

  return (
    <SortableContext items={cards.map((card) => card.id)} strategy={verticalListSortingStrategy}>
      <ul ref={setNodeRef} className={`flex min-h-[90px] flex-col gap-2 rounded-[14px] p-0.5 ${look}`}>
        {cards.length === 0 && (
          <li className="rounded-[14px] border border-dashed border-line-strong p-3.5 text-sm text-faint">
            Drop a requirement here
          </li>
        )}
        {cards.flatMap((card, index) => [
          index === limit && (
            <li
              key="line"
              className="mx-0.5 my-1 flex items-center gap-2.5 text-xs text-muted before:h-px before:flex-1 before:bg-line-strong after:h-px after:flex-1 after:bg-line-strong"
            >
              Not evaluated
            </li>
          ),
          <li key={card.id}>{renderCard(card)}</li>,
        ])}
      </ul>
    </SortableContext>
  );
}

/** The cards of a category, with the line after its limit. */
export function Column({ category, config: { limit, weight }, cards, target, renderCard, onAdd }: ColumnProps) {
  const headingId = useId();
  const { title, accent, explain } = COLUMNS[category];

  return (
    <section aria-labelledby={headingId} className="overflow-hidden rounded-[18px] bg-surface px-3 pb-3.5">
      <div className={`-mx-3 mb-3 border-t-6 px-4 pt-3.5 pb-2.5 ${accent}`}>
        <div className="flex items-center justify-between gap-2.5">
          <h2 id={headingId} className="text-base font-semibold">
            {title}
          </h2>
          <span className="text-[13px] text-muted tabular-nums">
            {Math.min(cards.length, limit)} of {limit}
          </span>
        </div>
        <p className="mt-0.5 min-h-[39px] text-[13px] text-muted">{explain(weight)}</p>
      </div>
      <CardList category={category} cards={cards} limit={limit} target={target} renderCard={renderCard} />
      <button
        type="button"
        data-focus-fallback
        className="mt-2 w-full rounded-[14px] border border-dashed border-line-strong p-2 text-muted hover:border-accent hover:text-accent-dark"
        onClick={onAdd}
      >
        + Add requirement
      </button>
    </section>
  );
}
