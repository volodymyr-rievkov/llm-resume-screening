/** The texts the fake LLM reads; its rules are in docs/specs/resume-screening-prototype/ui.md section 11.11. */
export const VACANCY = `Backend developer for a payments team

Critical: Python
Must have: Docker
Must have: Git
Nice to have: Kubernetes
`;

/** Makes the extraction last long enough for a reload to fall into it. */
export const SLOW_VACANCY = `${VACANCY}[slow]\n`;

export const LAST_QUOTE = "Ran Kubernetes clusters for two years";

const FILLER = Array.from({ length: 80 }, (_, index) => `Finished project number ${index + 1} on time.`);

/** Meets everything; an emoji and a long text stand before the quotes. */
export const STRONG_RESUME = [
  "Strong candidate 🚀",
  ...FILLER,
  "Wrote Python services for six years",
  "Shipped every service with Docker",
  "Reviewed changes in Git every day",
  LAST_QUOTE,
].join("\n");

export const WEAK_RESUME = "Weak candidate\nUsed Docker in one small project and maintained an internal wiki";

/** A text file for a file input. */
export const textFile = (name: string, text: string) => ({ name, mimeType: "text/plain", buffer: Buffer.from(text) });
