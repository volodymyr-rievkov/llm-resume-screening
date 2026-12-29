import type { components } from "./schema";

/** Short names for the generated types. */
type Schemas = components["schemas"];

export type Candidate = Schemas["CandidateResult"];
export type Category = Schemas["Category"];
export type CategoryConfig = Schemas["CategoryConfig"];
export type CategoryCount = Schemas["CategoryCount"];
export type Config = Schemas["ConfigOut"];
export type EvaluationStatus = Schemas["EvaluationStatusOut"];
export type FileText = Schemas["FileTextOut"];
export type Group = Schemas["Group"];
export type PendingCandidate = Schemas["PendingCandidate"];
export type QuoteLocation = Schemas["QuoteLocationOut"];
export type QuotePlace = Schemas["QuotePlaceOut"];
export type RatingView = Schemas["RatingView"];
export type Requirement = Schemas["RequirementOut"];
export type RequirementSource = Schemas["RequirementSource"];
export type Requirements = Schemas["RequirementsOut"];
export type RequirementsOrder = Schemas["RequirementsOrder"];
export type Results = Schemas["Results"];
export type Resume = Schemas["ResumeOut"];
export type ResumeAdded = Schemas["ResumeAddedOut"];
export type ResumeStatus = Schemas["ResumeStatus"];
export type ResumeText = Schemas["ResumeTextOut"];
export type Session = Schemas["SessionOut"];
export type SessionCreated = Schemas["SessionCreatedOut"];
export type Vacancy = Schemas["VacancyOut"];
export type VacancyName = Schemas["VacancyNameOut"];
export type VacancyText = Schemas["VacancyTextOut"];
