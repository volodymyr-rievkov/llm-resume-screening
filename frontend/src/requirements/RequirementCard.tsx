import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { InfoIcon, PencilIcon, XIcon } from "lucide-react";
import { type ComponentProps, useId } from "react";
import type { QuotePlace, Requirement } from "@/api/types";
import { QuoteText } from "@/components/QuoteText";
import { Tag } from "@/components/Tag";
import { Button } from "@/components/ui/button";

const ICON_BUTTON = "text-faint hover:text-ink aria-expanded:text-ink";

export interface CardActions {
  open: boolean;
  /** The only requirement cannot be deleted. */
  only: boolean;
  onToggle: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onShowQuote: (place: QuotePlace) => void;
}

/** A tag only for the model's quote that is not in the vacancy; a manual text has no quote to check. */
const quoteNotFound = (card: Requirement) => card.source === "llm" && card.quote_confirmed === false;

function IconButton({ label, className = "", ...props }: ComponentProps<typeof Button> & { label: string }) {
  return (
    <Button variant="ghost" size="icon-sm" aria-label={label} className={`${ICON_BUTTON} ${className}`} {...props} />
  );
}

/** Disabled, it keeps the focus, so that the reason is shown to the keyboard too. */
function DeleteButton({ only, onDelete }: Pick<CardActions, "only" | "onDelete">) {
  const reasonId = useId();
  return (
    <span className="group/delete relative">
      <IconButton
        label="Delete"
        disabled={only}
        focusableWhenDisabled
        aria-describedby={only ? reasonId : undefined}
        className="aria-disabled:cursor-not-allowed aria-disabled:opacity-35"
        onClick={onDelete}
      >
        <XIcon aria-hidden="true" />
      </IconButton>
      {only && (
        <span
          role="tooltip"
          id={reasonId}
          className="invisible absolute right-0 bottom-full z-10 mb-1 w-max max-w-[220px] rounded-md bg-ink px-2.5 py-1.5 text-xs text-surface group-focus-within/delete:visible group-hover/delete:visible"
        >
          At least one requirement is needed
        </span>
      )}
    </span>
  );
}

interface CardDetailsProps extends Pick<CardActions, "onShowQuote"> {
  id: string;
  card: Requirement;
}

function CardDetails({ id, card, onShowQuote }: CardDetailsProps) {
  return (
    <dl id={id} className="mt-2 mr-1.5 mb-1.5 border-t border-line pt-2.5 text-[13px] [&_dd]:mb-2 [&_dt]:text-muted">
      <dt>Source</dt>
      <dd>{card.source === "llm" ? "LLM" : "Manual"}</dd>
      {card.quote && (
        <>
          <dt>Quote from the vacancy</dt>
          <dd>
            <QuoteText
              text={card.quote}
              title="Show in the vacancy"
              place={card.quote_place}
              className="mt-1 bg-surface"
              onShow={onShowQuote}
            />
          </dd>
        </>
      )}
      {quoteNotFound(card) && <dd>This quote is not in the vacancy text. Check the requirement.</dd>}
      <dt>Status</dt>
      <dd>{card.included ? "Included in the evaluation" : "Not included, below the line"}</dd>
    </dl>
  );
}

interface RequirementCardProps {
  card: Requirement;
  actions: CardActions;
  /** What makes the card draggable; a plain card has neither. */
  root?: ComponentProps<"article">;
  /** The text is what takes the focus and the keys of a drag. */
  handle?: ComponentProps<"div">;
}

export function RequirementCard({ card, actions, root, handle }: RequirementCardProps) {
  const textId = useId();
  const detailsId = useId();
  const look = card.included
    ? "border-transparent bg-bg hover:-translate-y-0.5 hover:shadow-md motion-reduce:transition-none"
    : "border-dashed border-line-strong";

  return (
    <article
      {...root}
      aria-labelledby={textId}
      className={`rounded-[14px] border py-2 pr-2 pl-3.5 transition ${look} ${root?.className ?? ""}`}
    >
      <div
        {...handle}
        id={textId}
        className={`rounded-sm pt-1 wrap-anywhere ${handle ? "touch-none" : ""} ${card.included ? "" : "text-faint"}`}
      >
        {card.text}
      </div>
      <div className="mt-0.5 flex flex-wrap items-center justify-end gap-0.5">
        <span className="mr-auto flex flex-wrap gap-1">
          {quoteNotFound(card) && <Tag tone="warn">Quote not found</Tag>}
          {card.text_too_long && <Tag tone="warn">Too long</Tag>}
        </span>
        <IconButton
          label="Details"
          aria-expanded={actions.open}
          aria-controls={actions.open ? detailsId : undefined}
          onClick={actions.onToggle}
        >
          <InfoIcon aria-hidden="true" />
        </IconButton>
        <IconButton label="Edit" onClick={actions.onEdit}>
          <PencilIcon aria-hidden="true" />
        </IconButton>
        <DeleteButton only={actions.only} onDelete={actions.onDelete} />
      </div>
      {actions.open && <CardDetails id={detailsId} card={card} onShowQuote={actions.onShowQuote} />}
    </article>
  );
}

interface SortableCardProps {
  card: Requirement;
  actions: CardActions;
  /** The card is being dragged: this is the place it would take. */
  dragged: boolean;
  /** The card has just been dropped. */
  landed: boolean;
}

export function SortableCard({ card, actions, dragged, landed }: SortableCardProps) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition } = useSortable({
    id: card.id,
    attributes: { roleDescription: "draggable requirement" },
  });
  const state = `${dragged ? "opacity-35" : ""} ${landed ? "animate-land motion-reduce:animate-none" : ""}`;

  return (
    <RequirementCard
      card={card}
      actions={actions}
      root={{
        ...listeners,
        ref: setNodeRef,
        style: { transform: CSS.Translate.toString(transform), transition },
        className: `cursor-grab motion-reduce:transition-none! ${state}`,
      }}
      handle={{ ...attributes, ref: setActivatorNodeRef }}
    />
  );
}
