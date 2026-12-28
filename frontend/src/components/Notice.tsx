import type { ReactNode } from "react";

const TONES = {
  warn: { role: "status", colours: "bg-warn-soft text-warn" },
  bad: { role: "alert", colours: "bg-bad-soft text-bad" },
};

interface NoticeProps {
  tone?: keyof typeof TONES;
  action?: ReactNode;
  children: ReactNode;
}

export function Notice({ tone = "warn", action, children }: NoticeProps) {
  const { role, colours } = TONES[tone];
  return (
    <div
      role={role}
      className={`mb-4 flex flex-wrap items-center justify-between gap-3.5 rounded-lg px-3.5 py-3 ${colours}`}
    >
      <span>{children}</span>
      {action}
    </div>
  );
}
