import { useEffect, useLayoutEffect, useRef } from "react";
import { Navigate, Outlet, useMatch, useParams } from "react-router";
import { useConfig, useSession } from "@/api/queries";
import { ConfirmProvider } from "@/components/ConfirmProvider";
import { LoadError } from "@/components/LoadError";
import { Spinner } from "@/components/Spinner";
import { useIgnoreStrayFiles } from "@/lib/use-file-drop";
import { useEvaluationWatcher } from "@/results/useEvaluation";
import { DraftsProvider } from "./drafts";
import { ExpiredDialog } from "./ExpiredDialog";
import { Header } from "./Header";
import { InfoStrip } from "./InfoStrip";
import { isReachable } from "./steps";
import { storeSession } from "./stored-session";
import { useExpiry } from "./useExpiry";
import type { Loaded } from "./useLoaded";

function SessionShell({ sessionId }: { sessionId: string }) {
  const config = useConfig();
  const session = useSession(sessionId);
  const step = useMatch("/s/:sessionId/:step")?.params.step;
  const leaving = useRef(false);
  const loaded = session.data !== undefined;
  const ttlSeconds = config.data?.session_ttl_seconds;
  const ttlMs = loaded && ttlSeconds ? ttlSeconds * 1_000 : undefined;
  const expired = useExpiry(sessionId, ttlMs, leaving, session.refetch);

  useEvaluationWatcher(sessionId);
  useIgnoreStrayFiles();

  useEffect(() => {
    if (loaded) storeSession(sessionId);
  }, [loaded, sessionId]);

  // A step does not take over how far the last one was scrolled.
  useLayoutEffect(() => {
    if (step) window.scrollTo(0, 0);
  }, [step]);

  const content = () => {
    if (config.data && session.data) {
      return (
        <ConfirmProvider sessionId={sessionId} hidden={expired !== null}>
          <Header session={session.data} leaving={leaving} />
          <InfoStrip sessionId={sessionId} ttlSeconds={config.data.session_ttl_seconds} />
          <main className="mx-auto max-w-[1180px] px-6 py-9">
            {step && !isReachable(step, session.data) ? (
              <Navigate to={`/s/${sessionId}/vacancy`} replace />
            ) : (
              <Outlet context={{ config: config.data, session: session.data } satisfies Loaded} />
            )}
          </main>
        </ConfirmProvider>
      );
    }
    const error = config.error ?? session.error;
    const retrying = config.isFetching || session.isFetching;
    if (!error || retrying || error.code === "session_not_found") return <Spinner />;
    return <LoadError error={error} onRetry={() => Promise.all([config.refetch(), session.refetch()])} />;
  };

  return (
    <DraftsProvider sessionId={sessionId} expired={expired !== null}>
      {content()}
      {expired && ttlSeconds && <ExpiredDialog sessionId={sessionId} ttlSeconds={ttlSeconds} reason={expired} />}
    </DraftsProvider>
  );
}

export function SessionLayout() {
  const { sessionId } = useParams() as { sessionId: string };
  // Keyed: nothing of one session is carried over to the next.
  return <SessionShell key={sessionId} sessionId={sessionId} />;
}
