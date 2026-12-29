import {
  type Active,
  type CollisionDetection,
  closestCorners,
  type DragEndEvent,
  type DragOverEvent,
  type DragStartEvent,
  KeyboardSensor,
  type Over,
  PointerSensor,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { sortableKeyboardCoordinates } from "@dnd-kit/sortable";
import { type RefObject, useRef, useState } from "react";
import type { Config, Requirement } from "@/api/types";
import { useLoaded } from "@/session/useLoaded";
import { dragAnnouncements } from "./announcements";
import { type Board, columnOf, moveCard, toBoard, toOrder, withIncluded } from "./board";

interface Drag {
  board: Board;
  /** Null once the card is dropped. */
  activeId: number | null;
  /** The list the drag started from: once it changes, a dropped board is out of date. */
  items: Requirement[];
}

/** Closest corners, but no place at all for a pointer that has left the board. */
function withinBoard(boardRef: RefObject<HTMLElement | null>): CollisionDetection {
  return (args) => {
    const point = args.pointerCoordinates;
    const box = boardRef.current?.getBoundingClientRect() as DOMRect;
    const outside = point && (point.x < box.left || point.x > box.right || point.y < box.top || point.y > box.bottom);
    return outside ? [] : closestCorners(args);
  };
}

/** The place among the cards of a column that a card entering it takes. */
function entryIndex(cards: Requirement[], active: Active, over: Over): number {
  const index = cards.findIndex((card) => card.id === over.id);
  if (index < 0) return cards.length;
  const moving = active.rect.current.translated;
  const below = moving && moving.top + moving.height / 2 > over.rect.top + over.rect.height / 2;
  return below ? index + 1 : index;
}

/** The board with the card where it is dropped; on its own column itself it stays where it is. */
function dropped(board: Board, id: number, place: number | string): Board {
  const to = columnOf(board, place);
  if (place === to && columnOf(board, id) === to) return board;
  const index = board[to].findIndex((card) => card.id === place);
  return moveCard(board, id, to, index < 0 ? board[to].length : index);
}

/** The board during a drag and until the list has the drop; the list of the server otherwise. */
function useDragBoard(items: Requirement[], categories: Config["categories"]) {
  const [drag, setDrag] = useState<Drag | null>(null);
  const cached = toBoard(items);
  const current = drag && (drag.activeId !== null || drag.items === items);
  const board = current ? drag.board : cached;

  const start = (id: number) => setDrag({ board: cached, activeId: id, items });
  const enter = ({ active, over }: DragOverEvent) => {
    const id = Number(active.id);
    if (!over || columnOf(board, over.id) === columnOf(board, id)) return;
    const to = columnOf(board, over.id);
    const moved = moveCard(board, id, to, entryIndex(board[to], active, over));
    setDrag({ board: withIncluded(moved, categories), activeId: id, items });
  };
  const drop = (dropped: Board) => setDrag({ board: dropped, activeId: null, items });
  const reset = () => setDrag(null);
  return { cached, board, activeId: drag?.activeId ?? null, start, enter, drop, reset };
}

function useDragSensors() {
  return useSensors(
    // A distance, so that a click on a button of a card stays a click.
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
}

/** Drag and drop of the cards; `move` stores a new order and may ask first. */
export function useBoardDrag(items: Requirement[], move: (before: Board, after: Board) => Promise<boolean>) {
  const { config } = useLoaded();
  const { cached, board, activeId, start, enter, drop, reset } = useDragBoard(items, config.categories);
  const [landedId, setLandedId] = useState<number | null>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const sensors = useDragSensors();

  const onDragStart = ({ active }: DragStartEvent) => {
    setLandedId(null);
    start(Number(active.id));
  };

  const onDragEnd = async ({ active, over }: DragEndEvent) => {
    if (!over) return reset();
    const id = Number(active.id);
    const after = withIncluded(dropped(board, id, over.id), config.categories);
    setLandedId(id);
    if (JSON.stringify(toOrder(after)) === JSON.stringify(toOrder(cached))) return reset();
    drop(after);
    if (!(await move(cached, after))) reset();
  };

  return {
    board,
    activeId,
    landedId,
    boardRef,
    context: {
      sensors,
      collisionDetection: withinBoard(boardRef),
      accessibility: { announcements: dragAnnouncements(board) },
      onDragStart,
      onDragOver: enter,
      onDragEnd,
      onDragCancel: reset,
    },
  };
}
