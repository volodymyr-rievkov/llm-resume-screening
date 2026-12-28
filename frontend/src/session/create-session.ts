import { client, request } from "@/api/client";
import { markActivity } from "./activity";
import { storeSession } from "./stored-session";

/** A new session, stored and with a full time to live. */
export async function createSession(): Promise<string> {
  const { session_id } = await request(client.POST("/api/sessions"));
  markActivity();
  storeSession(session_id);
  return session_id;
}
