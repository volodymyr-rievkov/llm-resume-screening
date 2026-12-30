import { X } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetTitle } from "@/components/ui/sheet";

/** The part of the panel that scrolls. */
export const PANEL_BODY = "min-h-0 overflow-y-auto scroll-smooth px-6 pt-5 pb-10 motion-reduce:scroll-auto";

interface SidePanelProps extends Pick<ComponentProps<typeof SheetContent>, "initialFocus" | "finalFocus"> {
  title: string;
  /** Beside the title, at its start. */
  before?: ReactNode;
  /** The line under the title. */
  details?: ReactNode;
  onClose: () => void;
  children: ReactNode;
}

/** The sheet on the right with its header; see docs/specs/resume-screening-prototype/ui.md section 11.3. */
export function SidePanel({ title, before, details, initialFocus, finalFocus, onClose, children }: SidePanelProps) {
  return (
    <Sheet open onOpenChange={onClose}>
      <SheetContent
        showCloseButton={false}
        initialFocus={initialFocus}
        finalFocus={finalFocus}
        className="gap-0 text-[15px] data-[side=right]:w-[min(620px,94vw)] data-[side=right]:sm:max-w-[620px]"
      >
        <div className="flex items-center gap-4 px-6 pt-5">
          {before}
          <div className="min-w-0 flex-1">
            <SheetTitle className="truncate text-[19px] font-semibold" title={title}>
              {title}
            </SheetTitle>
            {details && <p className="text-muted tabular-nums">{details}</p>}
          </div>
          <SheetClose render={<Button variant="ghost" size="icon" aria-label="Close" title="Close" />}>
            <X aria-hidden="true" />
          </SheetClose>
        </div>
        {children}
      </SheetContent>
    </Sheet>
  );
}
