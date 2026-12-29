import { useOutletContext } from "react-router";
import type { Config, Session } from "@/api/types";

export interface Loaded {
  config: Config;
  session: Session;
}

/**
 * For the pages: what the layout rendered them with. Not read from the cache, which is emptied
 * while the page of a replaced session is still on the screen.
 */
export function useLoaded(): Loaded {
  return useOutletContext<Loaded>();
}
