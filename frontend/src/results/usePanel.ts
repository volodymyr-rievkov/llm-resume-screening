import { useState } from "react";

/** What the panel needs to know of its resume. */
export interface PanelResume {
  id: number;
  filename: string;
  shortened: boolean;
}

export type PanelTab = "evaluation" | "text";

/** The panel of one resume. `find` looks it up in the list of the page: without it there, the panel closes. */
export function usePanel(find: (id: number) => PanelResume | undefined) {
  const [opened, setOpened] = useState<{ id: number; tab: PanelTab }>();
  const resume = opened && find(opened.id);
  if (opened && !resume) setOpened(undefined);

  return {
    shown: opened && resume ? { resume, initialTab: opened.tab } : undefined,
    open: (id: number, tab: PanelTab) => setOpened({ id, tab }),
    close: () => setOpened(undefined),
  };
}
