import { DndContext, DragOverlay } from "@dnd-kit/core";
import { useRef, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useRequirements, useVacancy } from "@/api/queries";
import type { Category, QuotePlace, Requirement } from "@/api/types";
import { NEUTRAL_BUTTON } from "@/components/button-styles";
import { RetryNotice } from "@/components/LoadError";
import { Notice } from "@/components/Notice";
import { Spinner } from "@/components/Spinner";
import { Button } from "@/components/ui/button";
import { useQuoteMark } from "@/components/useQuoteMark";
import { useVacancyDraft } from "@/session/drafts";
import { useLoaded } from "@/session/useLoaded";
import { CATEGORIES, categoryConfig, toItems } from "./board";
import { Column, columnTitle } from "./Column";
import { type CardActions, RequirementCard, SortableCard } from "./RequirementCard";
import { RequirementDialog } from "./RequirementDialog";
import { useBoardDrag } from "./useBoardDrag";
import { useRequirementActions } from "./useRequirementActions";
import { VacancyPanel } from "./VacancyPanel";

/** What the dialog is open for: a new requirement of a category, or an existing one. */
type Editing = { category: Category } | { card: Requirement };

function EditedVacancyNotice({ sessionId }: { sessionId: string }) {
  const { session } = useLoaded();
  const { draft } = useVacancyDraft();
  const vacancy = useVacancy(sessionId, session.has_vacancy);
  const navigate = useNavigate();
  if (draft === null || vacancy.data === undefined || draft.text === vacancy.data.text) return null;
  return (
    <Notice
      action={
        <Button variant="outline" className={NEUTRAL_BUTTON} onClick={() => navigate(`/s/${sessionId}/vacancy`)}>
          Open vacancy
        </Button>
      }
    >
      The vacancy text was edited after these requirements were extracted.
    </Notice>
  );
}

interface EditorProps {
  editing: Editing;
  items: Requirement[];
  actions: ReturnType<typeof useRequirementActions>;
  onClose: () => void;
}

function Editor({ editing, items, actions, onClose }: EditorProps) {
  const { config } = useLoaded();
  const shared = { maxLength: config.max_requirement_chars, onClose };
  if ("card" in editing) {
    return (
      <RequirementDialog
        {...shared}
        title="Edit requirement"
        description="The source will change to Manual. The original quote stays in the details."
        submitLabel="Save"
        initial={editing.card.text}
        onSubmit={(text) => actions.edit(editing.card, text)}
      />
    );
  }
  return (
    <RequirementDialog
      {...shared}
      title={`Add to ${columnTitle(editing.category)}`}
      submitLabel="Add"
      initial=""
      onSubmit={(text) => actions.add(items, editing.category, text)}
    />
  );
}

/** Which card shows its details and what the dialog is open for. */
function useCards(
  items: Requirement[],
  actions: ReturnType<typeof useRequirementActions>,
  onShowQuote: CardActions["onShowQuote"],
) {
  const [openId, setOpenId] = useState<number | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const cardActions = (card: Requirement): CardActions => ({
    open: openId === card.id,
    only: items.length === 1,
    onToggle: () => setOpenId(openId === card.id ? null : card.id),
    onEdit: () => setEditing({ card }),
    onDelete: () => actions.remove(items, card),
    onShowQuote,
  });
  return { cardActions, editing, setEditing };
}

interface ColumnsProps {
  items: Requirement[];
  move: ReturnType<typeof useRequirementActions>["move"];
  cardActions: (card: Requirement) => CardActions;
  onAdd: (category: Category) => void;
}

/** The three columns, between which the cards are dragged. */
function Columns({ items, move, cardActions, onAdd }: ColumnsProps) {
  const { config } = useLoaded();
  const { board, activeId, landedId, boardRef, context } = useBoardDrag(items, move);
  const active = toItems(board).find((card) => card.id === activeId);

  const renderCard = (card: Requirement) => (
    <SortableCard
      card={card}
      actions={cardActions(card)}
      dragged={card.id === activeId}
      landed={card.id === landedId}
    />
  );

  return (
    <DndContext {...context}>
      {board.critical.length === 0 && (
        <Notice>
          Nothing is critical yet, so candidates will be ranked by score only. Drag a requirement to Critical if
          candidates cannot do without it.
        </Notice>
      )}
      <div ref={boardRef} className="grid grid-cols-1 items-start gap-[18px] md:grid-cols-3">
        {CATEGORIES.map((category) => (
          <Column
            key={category}
            category={category}
            config={categoryConfig(config.categories, category)}
            cards={board[category]}
            target={active?.category === category}
            renderCard={renderCard}
            onAdd={() => onAdd(category)}
          />
        ))}
      </div>
      {/* No flight to the new place: the card lands there itself, see SortableCard. */}
      <DragOverlay dropAnimation={null}>
        {active && (
          <div inert className="cursor-grabbing rounded-[14px] bg-surface shadow-lg">
            <RequirementCard card={active} actions={cardActions(active)} />
          </div>
        )}
      </DragOverlay>
    </DndContext>
  );
}

interface RequirementsProps {
  sessionId: string;
  onShowQuote: CardActions["onShowQuote"];
}

function Board({ sessionId, items, onShowQuote }: RequirementsProps & { items: Requirement[] }) {
  const actions = useRequirementActions(sessionId);
  const { cardActions, editing, setEditing } = useCards(items, actions, onShowQuote);

  return (
    <>
      <EditedVacancyNotice sessionId={sessionId} />
      <Columns
        items={items}
        move={actions.move}
        cardActions={cardActions}
        onAdd={(category) => setEditing({ category })}
      />
      {editing && <Editor editing={editing} items={items} actions={actions} onClose={() => setEditing(null)} />}
    </>
  );
}

function Requirements({ sessionId, onShowQuote }: RequirementsProps) {
  const requirements = useRequirements(sessionId);
  if (requirements.data)
    return <Board sessionId={sessionId} items={requirements.data.items} onShowQuote={onShowQuote} />;
  if (!requirements.error || requirements.isFetching) return <Spinner />;
  return <RetryNotice error={requirements.error} onRetry={() => requirements.refetch()} />;
}

/** The second step; see specs/resume-screening-prototype/ui.md section 11.6. */
export function RequirementsPage() {
  const { sessionId } = useParams() as { sessionId: string };
  const navigate = useNavigate();
  const [vacancyOpen, setVacancyOpen] = useState(false);
  const opener = useRef<HTMLElement>(null);
  const { mark, reveal, show } = useQuoteMark();
  const showVacancy = (place?: QuotePlace) => {
    opener.current = document.activeElement as HTMLElement;
    show(place);
    setVacancyOpen(true);
  };

  return (
    <>
      <div className="mb-5.5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[32px] leading-tight font-bold tracking-tight">Review the requirements</h1>
          <p className="mt-1.5 max-w-[65ch] text-muted">
            Drag cards between columns or across the line. Only cards above the line are evaluated; their order does not
            change the score.
          </p>
        </div>
        <Button variant="outline" className={NEUTRAL_BUTTON} onClick={() => showVacancy()}>
          Show vacancy
        </Button>
      </div>
      <Requirements sessionId={sessionId} onShowQuote={showVacancy} />
      <div className="mt-5 flex justify-end">
        <Button className="h-11 rounded-xl px-6 text-[15px]" onClick={() => navigate(`/s/${sessionId}/resumes`)}>
          To resumes
        </Button>
      </div>
      {vacancyOpen && (
        <VacancyPanel
          sessionId={sessionId}
          mark={mark}
          markRef={reveal}
          opener={opener}
          onClose={() => setVacancyOpen(false)}
        />
      )}
    </>
  );
}
