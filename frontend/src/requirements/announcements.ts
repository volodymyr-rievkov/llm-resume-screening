import type { Announcements, UniqueIdentifier } from "@dnd-kit/core";
import { type Board, columnOf, toItems } from "./board";
import { columnTitle } from "./Column";

/** What a screen reader says during a drag; `board` is the one on the screen. */
export function dragAnnouncements(board: Board): Announcements {
  const name = (id: UniqueIdentifier) => `“${toItems(board).find((card) => card.id === id)?.text}”`;
  const title = (place: UniqueIdentifier) => columnTitle(columnOf(board, place));
  const kept = (id: UniqueIdentifier) => `${name(id)} was not moved.`;

  return {
    onDragStart: ({ active }) => `Picked up ${name(active.id)} in ${title(active.id)}.`,
    // Silent over itself: it is there as soon as it is picked up, and that must still be heard.
    onDragOver: ({ active, over }) => {
      if (!over) return `${name(active.id)} is outside the columns.`;
      return over.id === active.id ? undefined : `${name(active.id)} is over ${title(over.id)}.`;
    },
    onDragEnd: ({ active, over }) => (over ? `${name(active.id)} was dropped in ${title(over.id)}.` : kept(active.id)),
    onDragCancel: ({ active }) => kept(active.id),
  };
}
