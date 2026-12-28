import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { expect } from "vitest";
import { buildConfig, buildFileText } from "./factories";
import { renderApp } from "./render";
import { type ResumesBackend, serveResumes } from "./session-backend";

/** A short text limit and room for few resumes, so that both are reached quickly. */
export const resumesConfig = () =>
  buildConfig({ session_ttl_seconds: 86_400, max_text_chars: 20, max_resumes_per_session: 5 });

export async function openResumes(backend: ResumesBackend = {}) {
  const served = serveResumes({ config: resumesConfig(), ...backend });
  const app = renderApp(`/s/${served.session.session_id}/resumes`);
  await screen.findByRole("button", { name: /^Drop files here/ });
  await waitFor(() => expect(app.queryClient.isFetching()).toBe(0));
  return { ...app, ...served };
}

export const fileOf = (name: string, size = 10) => new File([new Uint8Array(size)], name);

export const textOf = (text: string) => () => HttpResponse.json(buildFileText({ text }));

export const drop = (...files: File[]) =>
  fireEvent.drop(screen.getByRole("button", { name: /^Drop files here/ }), {
    dataTransfer: { files, types: ["Files"] },
  });

/** The rows of the list; toasts are list items too. */
export const rows = () => {
  const list = screen.queryByRole("list", { name: "Resumes" });
  return list ? within(list).queryAllByRole("listitem") : [];
};

/** The row of the list that shows `name`. */
export const row = (name: string) => rows().find((item) => within(item).queryByText(name)) as HTMLElement;
