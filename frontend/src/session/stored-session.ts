const KEY = "resume-screening.session";

export const readStoredSession = () => localStorage.getItem(KEY);

export const storeSession = (id: string) => localStorage.setItem(KEY, id);

export const clearStoredSession = () => localStorage.removeItem(KEY);
