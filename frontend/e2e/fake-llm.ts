/** A fake LLM provider; its rules are in docs/specs/resume-screening-prototype/ui.md section 11.11. */
import { createServer } from "node:http";
import { setTimeout as sleep } from "node:timers/promises";

const SLOW_MARKER = "[slow]";
const SLOW_MS = 2_000;
const PREFIXES = { critical: "Critical: ", must_have: "Must have: ", nice_to_have: "Nice to have: " };

const between = (start: string, end: string, text: string) =>
  text.slice(text.indexOf(start) + start.length, text.lastIndexOf(end));

const extract = (vacancy: string) =>
  Object.fromEntries(
    Object.entries(PREFIXES).map(([category, prefix]) => [
      category,
      vacancy
        .split("\n")
        .filter((line) => line.startsWith(prefix))
        .map((line) => ({ quote: line, text: line.slice(prefix.length) })),
    ]),
  );

function rate({ id, text }: { id: number; text: string }, resume: string) {
  const quote = resume.split("\n").find((line) => line.includes(text)) ?? null;
  const explanation = quote ? "Stated directly." : "Not mentioned.";
  return { requirement_id: id, quote, explanation, rating: quote ? 2 : 0 };
}

async function answer(prompt: string) {
  if (prompt.includes("<resume>\n")) {
    const requirements = JSON.parse(prompt.match(/Requirements:\n(.+)/)?.[1] ?? "");
    const resume = between("<resume>\n", "\n</resume>", prompt);
    return { ratings: requirements.map((item: { id: number; text: string }) => rate(item, resume)) };
  }
  const vacancy = between("<vacancy>\n", "\n</vacancy>", prompt);
  if (vacancy.includes(SLOW_MARKER)) await sleep(SLOW_MS);
  return extract(vacancy);
}

createServer(async (request, response) => {
  if (request.method === "GET") return response.end();
  const { model, messages } = JSON.parse(Buffer.concat(await request.toArray()).toString());
  const content = JSON.stringify(await answer(messages.at(-1).content));
  const message = { role: "assistant", content };
  response.setHeader("Content-Type", "application/json");
  response.end(
    JSON.stringify({
      id: "fake",
      object: "chat.completion",
      created: 0,
      model,
      choices: [{ index: 0, finish_reason: "stop", message }],
    }),
  );
}).listen(Number(process.argv[2]), process.argv[3]);
