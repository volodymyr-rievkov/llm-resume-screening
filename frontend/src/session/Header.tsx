import { Plus } from "lucide-react";
import type { RefObject } from "react";
import type { Session } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Stepper } from "./Stepper";
import { useStartOver } from "./useStartOver";

export function Header({ session, leaving }: { session: Session; leaving: RefObject<boolean> }) {
  const startOver = useStartOver(session.session_id, leaving);

  return (
    <header className="sticky top-0 z-10 bg-grad text-surface [&_:focus-visible]:outline-surface">
      <div className="mx-auto grid min-h-[60px] max-w-[1180px] grid-cols-[1fr_auto] items-center gap-x-3 px-6 py-2 md:grid-cols-[1fr_auto_1fr]">
        <span className="font-semibold">LLM-Assisted Resume Screening</span>
        <div className="order-last col-span-2 md:order-none md:col-span-1">
          <Stepper session={session} />
        </div>
        <Button
          variant="outline"
          className="justify-self-end border-surface/70 bg-transparent text-surface hover:bg-surface/15 hover:text-surface focus-visible:border-surface focus-visible:ring-surface/60"
          onClick={startOver}
        >
          <Plus aria-hidden="true" data-icon="inline-start" />
          New screening
        </Button>
      </div>
    </header>
  );
}
