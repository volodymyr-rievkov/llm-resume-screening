import { type Announcements, type DndContextProps, KeyboardSensor, PointerSensor } from "@dnd-kit/core";
import { sortableKeyboardCoordinates } from "@dnd-kit/sortable";
import { act, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import type { Requirements } from "@/api/types";
import { advance, useFakeClock } from "@/test/clock";
import { buildCandidate, buildEvaluationStatus, buildRequirements, buildResults } from "@/test/factories";
import { holdAnswer } from "@/test/held";
import {
  card,
  cardTexts,
  cloud,
  column,
  docker,
  openRequirements,
  python,
  requirement,
  sql,
} from "@/test/requirements-page";
import { server } from "@/test/server";

/** jsdom has no layout: the handlers of the context are called by the tests instead. */
const context = vi.hoisted(() => ({ props: {} as Record<string, unknown> }));

vi.mock("@dnd-kit/core", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@dnd-kit/core")>()),
  DndContext: (props: DndContextProps) => {
    context.props = props as Record<string, unknown>;
    return props.children;
  },
}));

const dnd = () => context.props as unknown as Required<DndContextProps>;
const rect = (top: number) => ({ top, left: 0, width: 100, height: 50, right: 100, bottom: top + 50 });
/** The dragged card, with the top it has been moved to. */
const active = (id: number, top?: number) => ({
  id,
  rect: { current: { translated: top === undefined ? null : rect(top) } },
});
const over = (id: number | string | null) => (id === null ? null : { id, rect: rect(100) });
type Handler = (event: never) => unknown;
const call = (handler: Handler, event: object) => act(async () => void (await handler(event as never)));

const start = (id: number) => call(dnd().onDragStart, { active: active(id) });
const move = (id: number, to: number | string, top?: number) =>
  call(dnd().onDragOver, { active: active(id, top), over: over(to) });
const end = (id: number, to: number | string | null) => call(dnd().onDragEnd, { active: active(id), over: over(to) });
/** A drop that opens a question: nothing can be awaited before the user answers it. */
const endAsking = (id: number, to: number | string) =>
  act(() => void dnd().onDragEnd({ active: active(id), over: over(to) } as never));

async function drag(id: number, to: number | string) {
  await start(id);
  await move(id, to);
  await end(id, to);
}

const order = (critical: number[], must_have: number[], nice_to_have: number[]) => [
  "PUT requirements/order",
  { critical, must_have, nice_to_have },
];
const columns = () => ["Critical", "Must have", "Nice to have"].map((name) => cardTexts(name));
const unchanged = [[python.text, sql.text], [], [docker.text, cloud.text]];
const evaluated = {
  evaluation: buildEvaluationStatus({ done: 1 }),
  results: buildResults({ evaluated: [buildCandidate()] }),
};

describe("dragging a requirement", () => {
  it("starts by pointer after a small distance, and by keyboard", async () => {
    await openRequirements();

    expect(dnd().sensors).toEqual([
      { sensor: PointerSensor, options: { activationConstraint: { distance: 5 } } },
      { sensor: KeyboardSensor, options: { coordinateGetter: sortableKeyboardCoordinates } },
    ]);
  });

  it("has a handle named by its text", async () => {
    await openRequirements();

    const handle = within(card(python.text)).getByRole("button", { name: python.text });
    expect(handle).toHaveAttribute("tabindex", "0");
    expect(handle).toHaveAttribute("aria-roledescription", "draggable requirement");
  });

  it("marks the place of the card and its column until the drop", async () => {
    await openRequirements();
    const list = () => within(column("Must have")).getByRole("list");
    expect(within(column("Must have")).getByText("Drop a requirement here")).toBeInTheDocument();

    await start(python.id);
    await move(python.id, "must_have");

    expect(card(python.text)).toHaveClass("opacity-35");
    expect(card(sql.text)).not.toHaveClass("opacity-35");
    expect(list()).toHaveClass("bg-accent-soft");
    expect(within(column("Must have")).queryByText("Drop a requirement here")).not.toBeInTheDocument();

    await end(python.id, "must_have");

    expect(card(python.text)).not.toHaveClass("opacity-35");
    expect(list()).not.toHaveClass("bg-accent-soft");
    expect(card(python.text)).toHaveClass("animate-land", "motion-reduce:animate-none");
    expect(card(sql.text)).not.toHaveClass("animate-land");

    await start(sql.id);
    expect(card(python.text)).not.toHaveClass("animate-land");
  });

  it("reorders a column", async () => {
    const { calls } = await openRequirements();

    await start(sql.id);
    await move(sql.id, python.id);
    await end(sql.id, python.id);

    expect(cardTexts("Critical")).toEqual([sql.text, python.text]);
    await waitFor(() => expect(calls).toEqual([order([sql.id, python.id], [], [docker.id, cloud.id])]));
    expect(screen.queryByText(/below the line$/)).not.toBeInTheDocument();
  });

  it("moves a card into a full column and tells which one was pushed out", async () => {
    const { calls } = await openRequirements();

    await start(python.id);
    await move(python.id, docker.id, 80);

    expect(cardTexts("Nice to have")).toEqual([python.text, docker.text, cloud.text]);
    expect(calls).toEqual([]);

    await end(python.id, python.id);

    expect(await screen.findByText(`“${docker.text}” is now below the line`)).toBeInTheDocument();
    expect(calls).toEqual([order([sql.id], [], [python.id, docker.id, cloud.id])]);
  });

  it.each([
    ["above the middle of", 80, [docker.id, python.id, cloud.id]],
    ["below the middle of", 120, [docker.id, cloud.id, python.id]],
  ])("enters a column %s a card", async (_case, top, ids) => {
    const { calls } = await openRequirements();

    await start(python.id);
    await move(python.id, cloud.id, top);
    await end(python.id, python.id);

    await waitFor(() => expect(calls).toEqual([order([sql.id], [], ids)]));
  });

  it("moves a card to an empty column", async () => {
    const { calls } = await openRequirements();

    await drag(python.id, "must_have");

    expect(cardTexts("Must have")).toEqual([python.text]);
    await waitFor(() => expect(calls).toEqual([order([sql.id], [python.id], [docker.id, cloud.id])]));
  });

  it("puts a card dropped on another column at its end", async () => {
    const { calls } = await openRequirements();

    await start(python.id);
    await end(python.id, "nice_to_have");

    await waitFor(() => expect(calls).toEqual([order([sql.id], [], [docker.id, cloud.id, python.id])]));
  });

  it.each([
    ["on itself", python.id],
    ["on its own column", "critical"],
  ])("sends nothing when the card is dropped %s", async (_case, target) => {
    const { calls } = await openRequirements();

    await drag(python.id, target);

    expect(columns()).toEqual(unchanged);
    expect(calls).toEqual([]);
  });

  it.each([
    ["a drop outside", () => end(python.id, null)],
    ["a cancel", () => call(dnd().onDragCancel, { active: active(python.id), over: null })],
  ])("restores the board after %s", async (_case, finish) => {
    const { calls } = await openRequirements();
    await start(python.id);
    await call(dnd().onDragOver, { active: active(python.id), over: null });
    await move(python.id, "must_have");
    expect(cardTexts("Must have")).toEqual([python.text]);

    await finish();

    expect(columns()).toEqual(unchanged);
    expect(calls).toEqual([]);
  });

  it("shows the drop while asking and restores the board when declined", async () => {
    const { user, calls } = await openRequirements(evaluated);

    await start(cloud.id);
    endAsking(cloud.id, docker.id);

    await screen.findByRole("alertdialog", { name: "Candidates will need a new evaluation" });
    expect(cardTexts("Nice to have", { hidden: true })).toEqual([cloud.text, docker.text]);
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(columns()).toEqual(unchanged));
    expect(calls).toEqual([]);
  });

  it("does not ask when every newly included requirement is rated", async () => {
    const rated = { ...cloud, rated: true };
    const { calls } = await openRequirements({
      ...evaluated,
      requirements: buildRequirements({ items: [python, sql, docker, rated] }),
    });

    await start(rated.id);
    await end(rated.id, docker.id);

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("changes the list before the server answers", async () => {
    const { state, queryClient, session } = await openRequirements();
    const held = holdAnswer(() => HttpResponse.json(state.requirements));
    state.failure = held.answer;

    await drag(python.id, "must_have");

    const cached = queryClient.getQueryData<Requirements>(["session", session.session_id, "requirements"]);
    expect(cached?.items.map((item) => [item.id, item.category, item.included])).toEqual([
      [sql.id, "critical", true],
      [python.id, "must_have", true],
      [docker.id, "nice_to_have", true],
      [cloud.id, "nice_to_have", false],
    ]);
    held.release();
    await waitFor(() => expect(queryClient.isMutating()).toBe(0));
  });

  it("restores the list of the server after an error", async () => {
    const { state } = await openRequirements();
    const message = "The requirements have changed. Try again.";
    state.failure = () => HttpResponse.json({ detail: { code: "requirements_changed", message } }, { status: 409 });

    await drag(python.id, "must_have");

    expect(await screen.findByText(message)).toBeInTheDocument();
    await waitFor(() => expect(columns()).toEqual(unchanged));
  });

  it("sends two quick moves one after the other and keeps the second on the screen", async () => {
    const { session, queryClient } = await openRequirements();
    const moved = requirement(python.id, "must_have", python.text);
    const first = holdAnswer(() => HttpResponse.json(buildRequirements({ items: [sql, moved, docker, cloud] })));
    const secondMoved = requirement(sql.id, "must_have", sql.text);
    const second = holdAnswer(() =>
      HttpResponse.json(buildRequirements({ items: [moved, secondMoved, docker, cloud] })),
    );
    const bodies: unknown[] = [];
    server.use(
      http.put(`/api/sessions/${session.session_id}/requirements/order`, async ({ request }) => {
        bodies.push(await request.json());
        return bodies.length === 1 ? first.answer() : second.answer();
      }),
    );
    const both = [[], [python.text, sql.text], [docker.text, cloud.text]];

    await drag(python.id, "must_have");
    await waitFor(() => expect(bodies).toHaveLength(1));
    await start(sql.id);
    await move(sql.id, python.id, 120);
    await end(sql.id, sql.id);

    expect(columns()).toEqual(both);
    expect(bodies).toHaveLength(1);
    first.release();

    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(columns()).toEqual(both);
    expect(bodies[1]).toEqual(order([], [python.id, sql.id], [docker.id, cloud.id])[1]);
    second.release();

    await waitFor(() => expect(queryClient.isMutating()).toBe(0));
    expect(columns()).toEqual(both);
  });

  it("does not read the old list when the move stops the evaluation", async () => {
    useFakeClock();
    const running = buildEvaluationStatus({ running: true, done: 1, pending: 1 });
    const { user, state, queryClient } = await openRequirements({ evaluation: running });
    const held = holdAnswer(() => HttpResponse.json(state.requirements));
    state.failure = held.answer;
    const reads = state.reads;

    await start(python.id);
    endAsking(python.id, "must_have");
    await user.click(await screen.findByRole("button", { name: "Stop and edit" }));
    await waitFor(() => expect(queryClient.isMutating()).toBe(1));
    state.evaluation = buildEvaluationStatus({ done: 1 });
    await advance(1_000);
    await waitFor(() => expect(queryClient.isFetching()).toBe(0));

    expect(state.reads).toBe(reads);
    expect(cardTexts("Must have")).toEqual([python.text]);
    held.release();
    await waitFor(() => expect(queryClient.isMutating()).toBe(0));
  });

  it("announces the requirement and the column", async () => {
    await openRequirements();
    const announcements = () => dnd().accessibility.announcements as Announcements;
    const event = (to: number | string | null) => ({ active: active(python.id), over: over(to) }) as never;

    expect(announcements().onDragStart(event(null))).toBe(`Picked up “${python.text}” in Critical.`);
    // A card is over itself as soon as it is picked up, which must not talk over that.
    expect(announcements().onDragOver(event(python.id))).toBeUndefined();
    expect(announcements().onDragOver(event(docker.id))).toBe(`“${python.text}” is over Nice to have.`);
    expect(announcements().onDragOver(event(null))).toBe(`“${python.text}” is outside the columns.`);
    expect(announcements().onDragEnd(event("must_have"))).toBe(`“${python.text}” was dropped in Must have.`);
    expect(announcements().onDragEnd(event(null))).toBe(`“${python.text}” was not moved.`);
    expect(announcements().onDragCancel(event(docker.id))).toBe(`“${python.text}” was not moved.`);
  });

  it.each([
    ["finds no place for a pointer outside the board", { x: 5, y: 5 }, []],
    ["finds the closest place for a pointer on the board", { x: 0, y: 0 }, [sql.id]],
    ["finds the closest place for the keyboard", null, [sql.id]],
  ])("%s", async (_case, pointerCoordinates, found) => {
    await openRequirements();

    const collisions = dnd().collisionDetection({
      active: active(python.id) as never,
      collisionRect: rect(0),
      droppableRects: new Map([[sql.id, rect(60)]]),
      droppableContainers: [{ id: sql.id }] as never,
      pointerCoordinates,
    });

    expect(collisions.map((collision) => collision.id)).toEqual(found);
  });
});
