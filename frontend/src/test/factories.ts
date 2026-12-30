import type * as Api from "@/api/types";
import type { VacancyDraft } from "@/session/vacancy-draft-storage";

/** A builder per API type; see docs/specs/resume-screening-prototype/ui.md section 11.10. */
function builder<T>(defaults: () => T) {
  return (overrides: Partial<T> = {}): T => ({ ...defaults(), ...overrides });
}

export const buildCategoryConfig = builder<Api.CategoryConfig>(() => ({ limit: 4, weight: 0.5 }));

export const buildConfig = builder<Api.Config>(() => ({
  file_extensions: [".docx", ".pdf", ".txt"],
  max_file_bytes: 2_000_000,
  min_text_chars: 40,
  max_text_chars: 8_000,
  max_requirement_chars: 120,
  max_vacancy_name_chars: 80,
  max_resumes_per_session: 20,
  session_ttl_seconds: 3_600,
  categories: {
    critical: buildCategoryConfig({ weight: 0.6 }),
    must_have: buildCategoryConfig({ weight: 0.3 }),
    nice_to_have: buildCategoryConfig({ weight: 0.1 }),
  },
}));

export const buildSessionCreated = builder<Api.SessionCreated>(() => ({ session_id: "session-1" }));

export const buildSession = builder<Api.Session>(() => ({
  session_id: "session-1",
  has_vacancy: false,
  requirement_count: 0,
  resume_count: 0,
  extracting: false,
  extraction_failed: false,
}));

export const buildVacancy = builder<Api.Vacancy>(() => ({ name: "Backend developer", char_count: 500, changed: true }));

export const buildVacancyText = builder<Api.VacancyText>(() => ({
  name: "Backend developer",
  text: "We are looking for a backend developer.",
}));

export const buildVacancyName = builder<Api.VacancyName>(() => ({ name: "Backend developer" }));

export const buildVacancyDraft = builder<VacancyDraft>(() => ({
  name: "Backend developer",
  text: "A draft of the vacancy that is long enough to be extracted.",
  file: null,
}));

export const buildFileText = builder<Api.FileText>(() => ({ text: "Text of the file", char_count: 16 }));

export const buildRequirement = builder<Api.Requirement>(() => ({
  id: 1,
  position: 0,
  category: "critical",
  text: "Three years of Python",
  quote: "3+ years of Python",
  quote_confirmed: true,
  quote_place: null,
  source: "llm",
  included: true,
  text_too_long: false,
  rated: false,
}));

export const buildRequirements = builder<Api.Requirements>(() => ({ items: [buildRequirement()] }));

export const buildResume = builder<Api.Resume>(() => ({
  id: 1,
  filename: "jane-doe.pdf",
  char_count: 1_200,
  shortened: false,
  status: "pending",
  error: null,
}));

export const buildResumeAdded = builder<Api.ResumeAdded>(() => ({ resume: buildResume(), duplicate: false }));

export const buildQuoteLocation = builder<Api.QuoteLocation>(() => ({ requirement_id: 1, start: 0, end: 4 }));
export const buildResumeText = builder<Api.ResumeText>(() => ({ text: "Jane Doe, Python developer." }));

export const buildEvaluationStatus = builder<Api.EvaluationStatus>(() => ({
  running: false,
  pending: 0,
  processing: 0,
  done: 0,
  failed: 0,
}));

export const buildCategoryCount = builder<Api.CategoryCount>(() => ({ met: 1, total: 1 }));

export const buildRatingView = builder<Api.RatingView>(() => ({
  requirement_id: 1,
  category: "critical",
  requirement_text: "Three years of Python",
  rating: 2,
  explanation: "Five years of Python are listed.",
  quote: "Python, 5 years",
  evidence_confirmed: true,
}));

export const buildCandidate = builder<Api.Candidate>(() => ({
  resume_id: 1,
  filename: "jane-doe.pdf",
  shortened: false,
  model: "test-model",
  rank: 1,
  group: "all_critical_met",
  score: 100,
  counts: { critical: buildCategoryCount() },
  unconfirmed_count: 0,
  ratings: [buildRatingView()],
}));

export const buildPendingCandidate = builder<Api.PendingCandidate>(() => ({
  resume_id: 2,
  filename: "john-roe.pdf",
  shortened: false,
  status: "pending",
  error: null,
}));

export const buildResults = builder<Api.Results>(() => ({ evaluated: [buildCandidate()], not_evaluated: [] }));
