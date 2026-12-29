import type { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { NEUTRAL_BUTTON } from "./button-styles";
import { Notice } from "./Notice";

/** What could not be loaded, where it would be. */
export function RetryNotice({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  return (
    <Notice
      tone="bad"
      action={
        <Button variant="outline" className={NEUTRAL_BUTTON} onClick={onRetry}>
          Try again
        </Button>
      }
    >
      {error.message}
    </Notice>
  );
}

export function LoadError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  return (
    <main className="mx-auto max-w-[760px] px-6 py-9">
      <RetryNotice error={error} onRetry={onRetry} />
    </main>
  );
}
