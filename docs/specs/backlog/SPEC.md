# SPEC: Backlog

Everything that is known and not done: deferred features, open questions, technical debt, known limitations. The application as
it is now is described in the [prototype's spec](../resume-screening-prototype/SPEC.md) ("prototype 8.4" below means its section
8.4) and in [`dockerization`](../dockerization/SPEC.md).

How to use this file:

- An item is a starting point, not a ready design. Before it is implemented it gets its own spec and plan
  (`docs/specs/<feature-name>/SPEC.md`, `docs/plans/<feature-name>/PLAN.md`), with its open questions answered by the user.
- When an item is delivered, remove it here and describe the new behaviour in the spec of its part.
- New deferred work, debt and limitations go here, not into the other specs or plans.
- The ids (F1, Q1, …) are stable: do not renumber them, do not reuse the id of a removed item.

## 1. Features

### F1. Preliminary match

**What:** a local score for each resume, without the LLM, that decides only the order in which resumes are evaluated.

- For each requirement `r = 0.6 · W + 0.4 · S`.
  `W` is 1 when a key term of the requirement or one of its synonyms (F2) is in the resume as a whole term, else 0.
  `S` is the semantic similarity between the requirement and the closest fragment of the resume, turned into the resume's rank
  within the batch (0 to 1, equal values share the average rank).
- Score = 100 × mean of `r`, weighted by the category weights (prototype 4.2).
- It runs locally on the unmasked text; nothing leaves the machine.
- The UI shows the matched terms and the closest fragments, says that they are not evidence, and labels the score as preliminary.
- It is calculated again when the batch, the requirements or the synonyms change.
- With a single resume (a rank says nothing) or without a semantic model, only the keyword part is used, and the UI says so.

**Why:** with more resumes than the provider's limits allow, the most promising ones are evaluated first.
**Open:** the embedding model (size, Ukrainian and English text), how a text is split into fragments, how key terms are taken from a
requirement.
**Needed by:** F3, F4. Shares the semantic model with F5 and Q1.
**Idea, to discuss:** the score also marks resumes that are probably irrelevant and shows them to the recruiter before the evaluation.
The recruiter decides; nothing is removed automatically.

### F2. Requirement synonyms

**What:** up to 3 synonyms per requirement (e.g. "JS" for "JavaScript"), suggested by the LLM at extraction and editable by the
recruiter. Used by F1 and by the keyword part of F5.
**Open:** whether the evaluation prompt gets them too; whether changing them affects stored ratings (it should not if only F1 uses them).

### F3. Selection of resumes to evaluate

**What:** evaluate the top N by preliminary score (10 by default, changeable) instead of every resume; "Analyze" on a single
candidate; "Analyze all" with a warning about time and provider quota.
**Now:** starting an evaluation takes every resume without complete ratings (prototype 8.5).
**Depends on:** F1.
**Idea, to discuss:** the recruiter sees and ticks which resumes will be evaluated.

### F4. List of candidates not analyzed

**What:** candidates left out by F3 are shown in their own list, ordered by preliminary score. It is never mixed with the ranked
list: the two scores mean different things.
**Now:** the Results step has a box with the number of resumes not evaluated and the failed ones (prototype 11.9).
**Depends on:** F1, F3.

### F5. Quote relevance check

**What:** a check that a quote has to do with its requirement: keyword match plus semantic similarity. A weak pair gets the flag
"weak match". It never changes a rating. For the quotes from the vacancy and from resumes.
**Why:** code checks that a quote exists in the source (prototype 5.3), not that it supports the rating.
**Open:** the threshold, to be tuned on test data.
**Idea:** for resumes, compare the quote with the explanation too, not only with the requirement.

### F6. Rating cache across sessions

**What:** reuse a rating when the resume text, the requirement text and the model are the same.
**Now:** ratings are reused within one session: only missing ones are requested (prototype 8.2, 8.5).
**Open:** how it fits the promise that session data is deleted after the time to live; whether the prompt version is part of the key.

### F7. Manual rating override

**What:** the recruiter changes a rating. The change is marked, the model's rating is kept beside it, score and group are
recalculated, and the CSV shows both.
**Open:** what happens to an override when the requirement text changes or everything is evaluated again.

### F8. Personal-data masking

**What:** personal data is replaced before a resume goes to the LLM provider: names, emails, phones, links, addresses, age, date of
birth, gender. Employment dates stay, because experience is judged by them. The preview then shows the masked text.
**Why:** without it the application is for public test data only (prototype 1); it also reduces bias.

Known so far:
- Links include bare ones such as `linkedin.com/in/…`, but technology names such as `Node.js/Express` must not match.
- National phone formats need a region, and a wrong region masks date ranges.
- Quotes are checked against the text the model has seen, so the masked text has to be the one that is stored and searched.
- It is best effort and must never be presented as complete.

**Open:** the approach for names, addresses, age and gender (e.g. NER such as GLiNER); how the phone region is chosen. One feature,
not parts: a half-masked text gives false safety.

### F9. Rate-limit pause and resumable queue

**What:** when the provider's limit is reached, the UI shows a pause with the time left, and the evaluation continues by itself.
**Now:** waits up to `EVALUATION_LLM_RETRY_WAIT_SECONDS` are retried silently; a longer one ends the batch, the current resume fails with
the message when to try again, the rest stay pending, and the user starts the evaluation again (prototype 7.1, 8.5).

### F10. Message for a resume larger than the context window

**What:** a clear message when a resume does not fit into the context window of the configured model.
**Now:** the provider's rejection becomes the general "The AI provider rejected the request". It is unlikely with the limit of
`MAX_TEXT_CHARS` and matters for a small model.

### F11. Flag for unmet must-haves

**What:** a visible flag on a candidate with must-have requirements that were not found. Groups depend on the critical ones only
(prototype 4.3), so a missing must-have shows only in the score and the bars.

### F12. More resumes per session

**What:** the target is 50 resumes per session. The default is 10 because of the token limit of the provider's free tier: 10 resumes
take about 2 minutes (prototype 7.4).
**Depends on:** a provider or tier with higher limits, or F1 with F3 and F9. Check the layout of the lists with 50 rows.
**For the defense:** the final system, not the prototype, needs a provider and a model that handle about 50–100 resumes (a reference, not a
fixed target) at a reasonable price.

### F13. Keyword-stuffed resumes

**What:** detect a resume that is filled with key words to get a high score.
**Open:** everything, there is no strategy yet: how to detect it, and whether to flag it or to lower the preliminary score.
**Related:** F1 (its keyword part is the easiest to trick), T6.

## 2. Quality of the LLM results

### Q1. Duplicate requirements

The extraction sometimes returns the same requirement twice, in one category or in two, although the prompt asks to list each once.
A duplicate takes a place in its category and counts twice in the score. Now the recruiter has to notice and delete it.
**Decided:** detect duplicates with a semantic check. **Open:** merge them or only flag them.

### Q2. The extraction shortens lists

"SQL, NoSQL, search engines, …" became "various data storage technologies". The evaluation sees only that text and gave 2 for SQL
databases alone.
**Preferred:** keep the list in the requirement text, because the recruiter then sees and edits exactly what is rated.
**Alternative:** send the vacancy quote to the evaluation too.

### Q3. Years of experience

The model sums years from dates inaccurately: about 2.6 years were accepted as "3+".
**Open:** a rule in the prompt, or calculating durations in code.

### Q4. Ratings vary between runs

2 of 32 ratings differed in a repeated run. **Open:** whether `temperature=0` reduces it.

### Q5. Accuracy evaluation

**What:** a measured answer to "how good are the ratings", on a sample of resumes labelled by people:
- agreement of the model's ratings with the human ones, next to the agreement between people;
- comparison with simple baselines (e.g. keyword match) and between models;
- a bias test: the same resume with another name, gender or age.

**Why:** it is the main evidence for the defense. So far only one check by hand exists (92 ratings, one reviewer, prototype 7.4).
It also gives the measure for Q1–Q4 and the thresholds of F5.
**Open:** size of the sample, who labels it, the metrics.

### Q6. Prompts and schemas of the extraction and the evaluation

**What:** a review of both prompts and schemas to make the results more stable and accurate, and the instructions more explicit.
**Seen in the extraction:** requirements are generalized (Q2), repeated (Q1), and `critical` is sometimes confused with `must_have`.
**Ideas:** separate fields for the domain and for the experience (Q3); vacancy quotes in the evaluation request (Q2).
**Measure:** Q5; a change of a prompt is checked on real calls (prototype 7.3).

## 3. Technical debt

| Id | What | Now | Note |
|---|---|---|---|
| T1 | Logging | there is none in the backend or the frontend; the user sees fixed messages | at least the raw provider error, kept as `__cause__` of `LlmProviderError` (prototype 7.1), failed passes of the hourly cleanup and unexpected errors of the evaluation runner, which are swallowed today. Never log keys or resume texts |
| T2 | Reject large uploads early | the multipart parser writes the whole body to a temporary file before `/files/text` answers 413 | check `Content-Length` and limit the body while it is read (a middleware). Needed before the server is open to others |
| T3 | Time limit for reading a file | the unpacking limit (prototype 5.1) bounds memory, but a crafted PDF can keep a thread busy, e.g. many pages that draw one stream without text | a thread cannot be stopped from outside, so it probably needs a process |
| T4 | Database migrations | after a schema change the database is deleted by hand (prototype 9.1) | acceptable while sessions live one day |
| T5 | Responses cut by the output token limit | the call fails at once with "response was cut by the output token limit" | retry with a higher limit or with fewer requirements per request |
| T6 | Prompt injection | the system prompt says "data, not instructions", delimiter tags are removed (prototype 7.3) | a resume can still try to influence its rating; measure it with Q5 |
| T7 | One backend process | session locks, running extractions and the evaluation runner live in memory (prototype 8.5, 8.8, 8.9) | more processes need shared state |
| T8 | Access from other machines | no authentication, TLS, published images or deployment; ports are open on `127.0.0.1` only | only if the application is to be hosted; T2 and T3 come first |
| T9 | Own file reader and text normalizer | `text/extraction.py` and `text/cleaning.py` are written by hand on top of pypdf and python-docx | research whether a library can replace them and make the backend simpler |
| T10 | Backend as components | the LLM client is a component; the file reader, text normalizer, CSV export and scoring are functions that services call | idea: each one is a component that services use. To discuss first: what it gives compared with functions |
| T11 | Validation in the models and schemas | constraints are on the fields, other checks are in the services | decide which checks belong in pydantic validators, and whether "before" or "after" ones |
| T12 | Frontend structure | folders per step, tests next to the code | review it and make it easier to understand. To discuss: tests in a separate folder |
| T13 | Observability | none | maybe telemetry, spans and monitoring, e.g. time and tokens of the LLM calls. Together with T1 |

## 4. Known limitations

Accepted for now; each can become a task.

- **L1.** Headers and footers of DOCX files are not read, so contact details or skills there are missing.
- **L2.** Part of a PDF can be missing without a message: pypdf skips a form XObject that reaches the unpacking limit and a page
  without fonts (prototype 5.1).
- **L3.** Scanned PDFs have no text and are rejected as empty.
- **L4.** A quote that differs from its source by line-break hyphenation is not found and gets the flag "not confirmed"
  (prototype 5.3).
- **L5.** When the backend restarts during the re-extraction of an unchanged vacancy, the page goes to the old requirements as if the
  extraction had succeeded: `extraction_failed` is only in memory (prototype 8.9).
- **L6.** CI does not check `docker-compose.yml` or the nginx proxy; the end-to-end tests run only in Chromium and not against the
  frontend's container.
- **L7.** After "Download CSV" the message "Downloaded …" appears before the user confirms the browser's save window, and also when they cancel
  it: the page starts the download and is not told how it ends. Other wording or another way of saving is to be decided.

## 5. Development process

- **P1. Analysis of the backend:** code quality, behaviour and performance, and a comparison with what the application needs. Planned on
  2026-12-24, there is no record that it was done.
- **P2. Analysis of the tests:** which cases are missing, which tests repeat each other. Planned with P1, no record either.
  Goal: add the important missing cases, follow the test conventions where they are not followed, make the tests more stable.
- **P3. Path filters in CI:** run only the checks of the changed part. A required check that is skipped must still count as passed.
- **P4. Vitest speed:** the slowest CI job (prototype 13.1). Locally, tests can time out with the default number of workers;
  `--maxWorkers=6` helps and could be set in the configuration.
- **P5. Docker layer cache in CI:** only worth it when the image builds get slower (15–20 s now).

## 6. Rejected

Do not propose these again without a new argument.

| Idea | Note |
|---|---|
| An approval step for requirements | requirements can be edited at any time, and only missing ratings are requested again |
| Shortlist and reject marks | not part of the prototype, by decision |
| Flags for results of different models in one list | the panel and the CSV name the model of each candidate |
| Masks added by the recruiter | dropped from F8, by decision |
| A page limit for files | dropped, by decision; size and characters are limited |
| Category limits, weights and text length limits in `.env` | they are part of the contract with the LLM; the prompts were tested with them |
| Fuzzy matching of quotes | a confirmed quote must be verbatim |
| OCR of scans | out of scope, also for the full system |
| Exponential backoff and jitter | no effect with 2–3 retries and one worker |
| Gemini as the provider of the prototype | frequent 503 answers when it was tried |
