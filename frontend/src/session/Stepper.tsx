import { NavLink, useMatch } from "react-router";
import type { Session } from "@/api/types";
import { isReachable, STEPS } from "./steps";

const STEP = "flex items-center gap-2 rounded-full px-3.5 py-1.5";
const NUMBER = "grid size-5 place-items-center rounded-full border text-xs font-semibold";

export function Stepper({ session }: { session: Session }) {
  const current = useMatch("/s/:sessionId/:step")?.params.step;
  const currentIndex = STEPS.findIndex((step) => step.path === current);

  return (
    <nav aria-label="Steps" className="flex flex-wrap justify-center gap-1">
      {STEPS.map(({ path, label }, index) => {
        const active = index === currentIndex;
        const number = (
          <b
            aria-hidden="true"
            className={`${NUMBER} ${active ? "border-accent-soft bg-accent-soft text-ink" : "border-surface/60"}`}
          >
            {index + 1}
          </b>
        );
        if (!isReachable(path, session)) {
          return (
            <button
              key={path}
              type="button"
              disabled
              className={`${STEP} text-surface/75 opacity-65 disabled:cursor-not-allowed`}
            >
              {number}
              {label}
            </button>
          );
        }
        return (
          <NavLink
            key={path}
            to={`/s/${session.session_id}/${path}`}
            aria-current="step"
            className={`${STEP} ${active ? "bg-surface font-semibold text-accent-dark" : "text-surface/85 hover:bg-surface/15"}`}
          >
            {number}
            {label}
          </NavLink>
        );
      })}
    </nav>
  );
}
