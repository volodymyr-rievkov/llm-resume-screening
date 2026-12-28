import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { createQueryClient } from "@/app/query-client";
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
