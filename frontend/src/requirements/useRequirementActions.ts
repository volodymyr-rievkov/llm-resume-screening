import { client, request } from "@/api/client";
import type { Category, Requirement, Requirements } from "@/api/types";
import { useConfirm } from "@/components/ConfirmProvider";
import { useLoaded } from "@/session/useLoaded";
import { categoryConfig, newlyIncluded, toBoard, withIncluded } from "./board";
import { useRequirementChange } from "./useRequirementChange";
import { useRequirementSave } from "./useRequirementSave";

/** The new requirement is the last one of the list. */
function addedNotice({ items }: Requirements) {
  return items[items.length - 1]?.included ? "Requirement added" : "Added below the line. Drag it up to include it.";
}

/** Adding, editing and deleting; `items` is the list on the screen. */
export function useRequirementActions(sessionId: string) {
  const { config } = useLoaded();
  const { run } = useRequirementChange(sessionId);
  const save = useRequirementSave(sessionId);
  const confirm = useConfirm();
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

  const remove = async (items: Requirement[], card: Requirement) => {
    const question = { title: "Delete this requirement?", body: card.text, confirmLabel: "Delete", destructive: true };
    if (!(await confirm(question))) return;
    const after = withIncluded(toBoard(items.filter((item) => item.id !== card.id)), config.categories);
    const params = { path: { ...path, requirement_id: card.id } };
    const url = "/api/sessions/{session_id}/requirements/{requirement_id}";
    await run({
      needsRating: newlyIncluded(toBoard(items), after).some((item) => !item.rated),
      apply: () => save({ send: () => request(client.DELETE(url, { params })), notice: () => "Requirement deleted" }),
    });
  };

  return { add, edit, remove };
}
