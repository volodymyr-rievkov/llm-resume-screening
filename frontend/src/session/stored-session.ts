import { attempt } from "@/lib/attempt";

const KEY = "resume-screening.session";

export const readStoredSession = () => attempt(() => localStorage.getItem(KEY));

export const storeSession = (id: string) => attempt(() => localStorage.setItem(KEY, id));

export const clearStoredSession = () => attempt(() => localStorage.removeItem(KEY));
