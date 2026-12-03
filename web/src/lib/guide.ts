/*
  How-to answers about RegLens itself ("how do I subscribe?", "where is the tracker?"), for the
  chat and the ask box. Fixed text from guide.json, never searched or sent to an LLM; the
  Slack command reads an exact copy (api/src/reglens_api/guide.json). The patterns are written
  so that questions about RBI rules ("within a calendar month…") never match.
*/
import data from "./guide.json";

export type GuideTopic = { id: string; title: string; answer: string; links: [string, string][] };

const INTENT = new RegExp(data.intent, "i");
const TOPICS = data.topics.map((t) => ({
  re: new RegExp(t.pattern, "i"),
  topic: { id: t.id, title: t.title, answer: t.answer, links: t.links as [string, string][] },
}));

/** The guide topic a question about using RegLens asks for, or null for anything else. */
export function findGuide(question: string): GuideTopic | null {
  const q = question.split(/\s+/).filter(Boolean).join(" ");
  if (!INTENT.test(q)) return null;
  return TOPICS.find((t) => t.re.test(q))?.topic ?? null;
}
