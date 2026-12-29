import { useQueryClient } from "@tanstack/react-query";
import { client, request } from "@/api/client";
import { queryKeys } from "@/api/queries";
import type { Category, Requirement, Requirements } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { useLoaded } from "@/session/useLoaded";
import { type Board, categoryConfig, newlyIncluded, pushedOut, toBoard, toItems, toOrder, withIncluded } from "./board";
import { useRequirementChange } from "./useRequirementChange";
import { useRequirementSave } from "./useRequirementSave";

/** The new requirement is the last one of the list. */
function addedNotice({ items }: Requirements) {
  return items[items.length - 1]?.included ? "Requirement added" : "Added below the line. Drag it up to include it.";
}

const needsNewRating = (before: Board, after: Board) => newlyIncluded(before, after).some((item) => !item.rated);

/** Stores a new order of the cards; the list shows it before the server answers. */
function useMove(sessionId: string, run: ReturnType<typeof useRequirementChange>["run"]) {
  const save = useRequirementSave(sessionId);
  const queryClient = useQueryClient();
  const queryKey = queryKeys.requirements(sessionId);

  return (before: Board, after: Board) => {
    const pushed = pushedOut(before, after);
    const options = { params: { path: { session_id: sessionId } }, body: toOrder(after) };
    const send = () => request(client.PUT("/api/sessions/{session_id}/requirements/order", options));
    const apply = async () => {
      // A list asked for earlier must not undo the move.
      await queryClient.cancelQueries({ queryKey });
      queryClient.setQueryData<Requirements>(queryKey, { items: toItems(after) });
      save({ send, notice: () => pushed && `“${pushed.text}” is now below the line` });
    };
    return run({ needsRating: needsNewRating(before, after), apply });
  };
}

/** Every change of the requirements; `items` is the list on the screen. */
export function useRequirementActions(sessionId: string) {
  const { config } = useLoaded();
  const { run } = useRequirementChange(sessionId);
  const queryClient = useQueryClient();
  const save = useRequirementSave(sessionId);
  const confirm = useConfirm();
  const move = useMove(sessionId, run);
  const path = { session_id: sessionId };

  const add = (items: Requirement[], category: Category, text: string) => {
    const { limit } = categoryConfig(config.categories, category);
    const body = { category, text };
    const send = () => request(client.POST("/api/sessions/{session_id}/requirements", { params: { path }, body }));
    return run({
      needsRating: toBoard(items)[category].length < limit,
      apply: () => save({ send, notice: addedNotice }),
    });
  };

  const edit = (card: Requirement, text: string) => {
    const params = { path: { ...path, requirement_id: card.id } };
    const url = "/api/sessions/{session_id}/requirements/{requirement_id}";
    const send = () => request(client.PATCH(url, { params, body: { text } }));
    return run({ needsRating: card.included, apply: () => save({ send }) });
  };

  const remove = async (card: Requirement) => {
    const question = { title: "Delete this requirement?", body: card.text, confirmLabel: "Delete", destructive: true };
    if (!(await confirm(question))) return;
    // The list of now: it may have changed while the question was open.
    const { items } = queryClient.getQueryData(queryKeys.requirements(sessionId)) as Requirements;
    const after = withIncluded(toBoard(items.filter((item) => item.id !== card.id)), config.categories);
    const params = { path: { ...path, requirement_id: card.id } };
    const url = "/api/sessions/{session_id}/requirements/{requirement_id}";
    await run({
      needsRating: needsNewRating(toBoard(items), after),
      apply: () => save({ send: () => request(client.DELETE(url, { params })), notice: () => "Requirement deleted" }),
    });
  };

  return { add, edit, remove, move };
}
