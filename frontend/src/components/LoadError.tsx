import type { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { Notice } from "./Notice";

export function LoadError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  return (
    <main className="mx-auto max-w-[760px] px-6 py-9">
      <Notice
        tone="bad"
        action={
          <Button variant="outline" onClick={onRetry}>
            Try again
          </Button>
        }
      >
        {error.message}
      </Notice>
    </main>
  );
}
