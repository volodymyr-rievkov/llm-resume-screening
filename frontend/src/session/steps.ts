import type { Session } from "@/api/types";

export const STEPS = [
  { path: "vacancy", label: "Vacancy" },
  { path: "requirements", label: "Requirements" },
  { path: "resumes", label: "Resumes" },
  { path: "results", label: "Results" },
] as const;

/** Whether the session has what the step needs; see docs/specs/resume-screening-prototype/ui.md section 11.4. */
export function isReachable(step: string, session: Session): boolean {
  if (step === "vacancy") return true;
  if (session.extracting || session.requirement_count === 0) return false;
  if (step === "results") return session.resume_count > 0;
  return step === "requirements" || step === "resumes";
}
