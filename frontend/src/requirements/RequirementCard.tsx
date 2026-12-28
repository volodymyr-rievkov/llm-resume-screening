import { InfoIcon, PencilIcon, XIcon } from "lucide-react";
import { type ComponentProps, useId } from "react";
import type { Requirement } from "@/api/types";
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

function CardDetails({ id, card }: { id: string; card: Requirement }) {
  return (
    <dl id={id} className="mt-2 mr-1.5 mb-1.5 border-t border-line pt-2.5 text-[13px] [&_dd]:mb-2 [&_dt]:text-muted">
      <dt>Source</dt>
      <dd>{card.source === "llm" ? "LLM" : "Manual"}</dd>
      {card.quote && (
        <>
          <dt>Quote from the vacancy</dt>
          <dd>"{card.quote}"</dd>
        </>
      )}
      {quoteNotFound(card) && <dd>This quote is not in the vacancy text. Check the requirement.</dd>}
      <dt>Status</dt>
      <dd>{card.included ? "Included in the evaluation" : "Not included, below the line"}</dd>
    </dl>
  );
}

export function RequirementCard({ card, actions }: { card: Requirement; actions: CardActions }) {
  const textId = useId();
  const detailsId = useId();
  const look = card.included
    ? "border-transparent bg-bg hover:-translate-y-0.5 hover:shadow-md motion-reduce:transition-none"
    : "border-dashed border-line-strong";

  return (
    <article aria-labelledby={textId} className={`rounded-[14px] border py-2 pr-2 pl-3.5 transition ${look}`}>
      <p id={textId} className={`pt-1 wrap-anywhere ${card.included ? "" : "text-faint"}`}>
        {card.text}
      </p>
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
      {actions.open && <CardDetails id={detailsId} card={card} />}
    </article>
  );
}
