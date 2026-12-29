import { Loader2Icon } from "lucide-react";

export function Spinner() {
  return (
    <div role="status" aria-label="Loading" className="flex justify-center p-16 text-muted">
      <Loader2Icon aria-hidden="true" className="size-6 animate-spin" />
    </div>
  );
}
