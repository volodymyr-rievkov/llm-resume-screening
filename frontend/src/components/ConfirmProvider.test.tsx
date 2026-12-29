import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { createQueryClient } from "@/app/query-client";
import { focusInDialog, holdEnter } from "@/test/dialogs";
import { captureDownloads } from "@/test/downloads";
import { buildResults, buildSession, buildVacancyText } from "@/test/factories";
import { server } from "@/test/server";
import { serveSession } from "@/test/session-backend";
import { type ConfirmOptions, ConfirmProvider, useConfirm } from "./ConfirmProvider";

const options: ConfirmOptions = { title: "Delete it?", body: "It will be gone.", confirmLabel: "Delete" };

function Asker({ asked }: { asked: ConfirmOptions }) {
  const confirm = useConfirm();
  const [answer, setAnswer] = useState("none");
  return (
    <>
      <button type="button" onClick={async () => setAnswer(String(await confirm(asked)))}>
        Ask
      </button>
      <p>Answer: {answer}</p>
    </>
  );
}

/** Two questions, the second asked as soon as the first is answered. */
function Chain({ first, second }: { first: boolean; second: boolean }) {
  const confirm = useConfirm();
  const [answers, setAnswers] = useState<boolean[]>([]);
  const run = async () => {
    const one = await confirm({ ...options, confirmOnEnter: first });
    const two = await confirm({ ...options, title: "And now?", confirmOnEnter: second });
    setAnswers([one, two]);
  };
  return (
    <>
      <button type="button" onClick={run}>
        Ask
      </button>
      <p>Answers: {answers.join()}</p>
    </>
  );
}

async function ask(asked: ConfirmOptions = options, hidden = false) {
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={createQueryClient()}>
      <ConfirmProvider sessionId="session-1" hidden={hidden}>
        <Asker asked={asked} />
      </ConfirmProvider>
    </QueryClientProvider>,
  );
  await user.click(screen.getByRole("button", { name: "Ask" }));
  return user;
}

const closed = () => waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());

describe("useConfirm", () => {
  it.each([
    ["Delete", "true"],
    ["Cancel", "false"],
  ])("answers the button %s with %s and closes", async (button, answer) => {
    const user = await ask();
    expect(screen.getByRole("alertdialog", { name: "Delete it?" })).toHaveAccessibleDescription("It will be gone.");

    await user.click(screen.getByRole("button", { name: button }));

    await closed();
    expect(screen.getByText(`Answer: ${answer}`)).toBeInTheDocument();
  });

  it("answers Escape like Cancel", async () => {
    const user = await ask();

    await user.keyboard("{Escape}");

    await closed();
    expect(screen.getByText("Answer: false")).toBeInTheDocument();
  });

  it("takes its own cancel label and marks a destructive action", async () => {
    await ask({ ...options, cancelLabel: "Keep them", destructive: true });

    expect(screen.getByRole("button", { name: "Keep them" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete" })).toHaveClass("bg-bad");
  });

  it("shows nothing while it is hidden", async () => {
    await ask(options, true);

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("cannot be used without its provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});

    expect(() => render(<Asker asked={options} />)).toThrow("useConfirm needs a ConfirmProvider.");
  });
});

/** Testing Library's `act()` would render between the answer and the next question. */
async function withoutAct(run: () => Promise<void>) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", false);
  try {
    await run();
  } finally {
    vi.unstubAllGlobals();
  }
}

function serveResults() {
  const vacancy = buildVacancyText({ name: "QA lead" });
  serveSession({ session: buildSession({ has_vacancy: true }), results: buildResults(), vacancy });
}

describe("Enter in a question", () => {
  it.each([
    ["by default", {}, "true"],
    ["for a destructive question", { destructive: true }, "true"],
    ["not with confirmOnEnter false", { confirmOnEnter: false }, "false"],
  ])("confirms %s", async (_case, extra, answer) => {
    const user = await ask({ ...options, ...extra });
    await focusInDialog();

    await user.keyboard("{Enter}");

    await closed();
    expect(screen.getByText(`Answer: ${answer}`)).toBeInTheDocument();
  });

  it.each([
    [true, "true"],
    [false, "false"],
  ])("never starts on the download, confirmOnEnter %s", async (confirmOnEnter, answer) => {
    const files = captureDownloads();
    serveResults();
    const user = await ask({ ...options, offerCsv: true, confirmOnEnter });
    await screen.findByRole("button", { name: "Download CSV" });
    await focusInDialog();
    await user.keyboard("{Escape}");
    await closed();

    // The results are loaded now, so the download is there from the start.
    await user.click(screen.getByRole("button", { name: "Ask" }));
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
    await focusInDialog();
    await user.keyboard("{Enter}");

    await closed();
    expect(screen.getByText(`Answer: ${answer}`)).toBeInTheDocument();
    expect(files).toEqual([]);
  });

  it.each([true, false])("leaves Escape cancelling, confirmOnEnter %s", async (confirmOnEnter) => {
    const user = await ask({ ...options, confirmOnEnter });
    await focusInDialog();

    await user.keyboard("{Escape}");

    await closed();
    expect(screen.getByText("Answer: false")).toBeInTheDocument();
  });

  it.each([true, false])("answers nothing while Enter is held, confirmOnEnter %s", async (confirmOnEnter) => {
    const user = await ask({ ...options, confirmOnEnter });
    await focusInDialog();
    await user.keyboard("{Escape}");
    await closed();

    // The first press asks; its repeats land in the dialog.
    screen.getByRole("button", { name: "Ask" }).focus();
    await holdEnter();

    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText("Answer: false")).toBeInTheDocument();
  });

  it.each([
    [true, false, "true,false"],
    [false, true, "false,true"],
  ])("starts a following question anew, confirmOnEnter %s then %s", async (first, second, answers) => {
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={createQueryClient()}>
        <ConfirmProvider sessionId="session-1">
          <Chain first={first} second={second} />
        </ConfirmProvider>
      </QueryClientProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await focusInDialog();
    await user.keyboard("{Enter}");

    await screen.findByRole("alertdialog", { name: "And now?" });
    await focusInDialog();
    await user.keyboard("{Enter}");

    await closed();
    expect(screen.getByText(`Answers: ${answers}`)).toBeInTheDocument();
  });
});

/** Asks `asked` all at once. */
function Crowd({ asked }: { asked: ConfirmOptions[] }) {
  const confirm = useConfirm();
  const [answers, setAnswers] = useState<string[]>(asked.map(() => "none"));
  const ask = (options: ConfirmOptions, index: number) =>
    confirm(options).then((answer) => setAnswers((all) => all.with(index, String(answer))));
  return (
    <>
      <button type="button" onClick={() => asked.forEach(ask)}>
        Ask
      </button>
      <p>Answers: {answers.join()}</p>
    </>
  );
}

describe("questions asked while another is open", () => {
  const second = { ...options, title: "Second?", confirmLabel: "Yes" };
  const third = { ...options, title: "Third?", confirmLabel: "Yes" };
  const shown = (name: string) => screen.findByRole("alertdialog", { name });

  async function askAll(asked: ConfirmOptions[]) {
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={createQueryClient()}>
        <ConfirmProvider sessionId="session-1">
          <Crowd asked={asked} />
        </ConfirmProvider>
      </QueryClientProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Ask" }));
    return user;
  }

  it("wait for their turn and get their own answers", async () => {
    const user = await askAll([options, second, third]);

    expect(screen.getAllByRole("alertdialog")).toHaveLength(1);
    await focusInDialog("Delete it?");
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await shown("Second?");
    await waitFor(() => expect(screen.getByRole("button", { name: "Yes" })).toHaveFocus());
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await shown("Third?");
    await user.click(screen.getByRole("button", { name: "Yes" }));

    await closed();
    expect(screen.getByText("Answers: true,false,true")).toBeInTheDocument();
  });

  it("are declined unseen when the session ends", async () => {
    const user = await askAll([{ ...options, endsSession: true }, second, third]);

    await user.click(screen.getByRole("button", { name: "Delete" }));

    await closed();
    expect(screen.getByText("Answers: true,false,false")).toBeInTheDocument();
  });

  it("are shown when the end of the session is declined", async () => {
    const user = await askAll([{ ...options, endsSession: true }, second]);

    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(await shown("Second?")).toBeInTheDocument();
    expect(screen.getByText("Answers: false,none")).toBeInTheDocument();
  });
});

describe("a question asked as soon as another is answered", () => {
  it("starts on its own button, not where the focus was left", async () => {
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={createQueryClient()}>
        <ConfirmProvider sessionId="session-1">
          <Chain first={true} second={false} />
        </ConfirmProvider>
      </QueryClientProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await focusInDialog();

    // As a browser does it: the next question is asked before the answered one is off the screen.
    await withoutAct(async () => {
      screen.getByRole("button", { name: "Delete" }).click();
      await screen.findByRole("alertdialog", { name: "And now?" });
    });

    await waitFor(() => expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus());
  });
});

describe("offerCsv", () => {
  it("downloads the results and leaves the dialog open", async () => {
    const files = captureDownloads();
    const vacancy = buildVacancyText({ name: "QA lead" });
    serveSession({ session: buildSession({ has_vacancy: true }), results: buildResults(), vacancy });
    server.use(http.get("/api/sessions/session-1/results.csv", () => new HttpResponse("Rank")));
    const user = await ask({ ...options, offerCsv: true });
    const button = await screen.findByRole("button", { name: "Download CSV" });
    await user.click(button);

    await waitFor(() => expect(files).toHaveLength(1));
    expect(files[0]?.name).toMatch(/^QA_lead_results_/);
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  it("offers no download without an evaluated candidate", async () => {
    let asked = false;
    serveSession();
    server.use(
      http.get("/api/sessions/session-1/results", () => {
        asked = true;
        return HttpResponse.json(buildResults({ evaluated: [] }));
      }),
    );

    await ask({ ...options, offerCsv: true });

    await waitFor(() => expect(asked).toBe(true));
    expect(screen.queryByRole("button", { name: "Download CSV" })).not.toBeInTheDocument();
  });
});
