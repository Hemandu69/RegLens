/*
  How RegLens reads what someone types, in the ask box and the chat alike (the Slack command
  does the same in api/src/reglens_api/routes_slack.py):

  - a leading "/reglens" is dropped, so the Slack habit works everywhere;
  - "nbfc:", "bank:", "pa:" or "ppi:" narrows the business;
  - greetings and "help" get the help text, questions about RegLens itself ("what do you
    cover?") get the coverage list, and how-to questions ("how do I subscribe?") get the
    matching guide (lib/guide.ts). None is an RBI question, so none is searched or sent to
    an LLM.
*/

import { findGuide, type GuideTopic } from "./guide";

const PREFIXES: Record<string, string> = {
  bank: "bank",
  banks: "bank",
  nbfc: "digital_lender",
  lender: "digital_lender",
  "digital lender": "digital_lender",
  pa: "payment_aggregator",
  "payment aggregator": "payment_aggregator",
  ppi: "ppi_issuer",
  wallet: "ppi_issuer",
};

const GREETING = /^(help|\?|hi|hello|hey|thanks|thank you|ok|okay)\W*$/i;
const ABOUT =
  /^(?:what|which)(?: (?:topics|rules|directions|regulations|areas|subjects|things|questions))? (?:do|can|does) (?:you|reglens|it) (?:cover|know|answer|handle|do|help with)\b|^(?:what(?:'s| is) covered|coverage|what can i ask|what are you|who are you|what is reglens)\b/i;

export const COVERAGE = [
  "KYC (the Commercial Banks and NBFC KYC Directions, 2025)",
  "Digital lending (Chapter III of the NBFC and Commercial Banks Credit Facilities Directions, 2025)",
  "Fair conduct (NBFC Responsible Business Conduct Directions, 2025)",
  "Outsourcing (Managing Risks in Outsourcing Directions, 2025)",
  "Fraud risk (Fraud Risk Management Directions, 2026)",
  "Payment aggregators (Regulation of Payment Aggregators Directions, 2025)",
  "Wallets and prepaid instruments (Master Directions on PPIs, 2021)",
];

export type Command =
  | { kind: "help" }
  | { kind: "about" }
  | { kind: "guide"; topic: GuideTopic }
  | { kind: "ask"; business: string | null; question: string };

/** "/reglens nbfc: question" -> { kind: "ask", business: "digital_lender", question: "question" }. */
export function parseCommand(input: string): Command {
  let text = input.trim().replace(/^\/reglens\b/i, "").trim();
  if (!text || GREETING.test(text)) return { kind: "help" };
  let business: string | null = null;
  const m = /^([a-z ]{2,20}):\s*([\s\S]+)$/i.exec(text);
  if (m && PREFIXES[m[1].trim().toLowerCase()]) {
    business = PREFIXES[m[1].trim().toLowerCase()];
    text = m[2].trim();
  }
  if (ABOUT.test(text)) return { kind: "about" };
  const topic = findGuide(text);
  if (topic) return { kind: "guide", topic };
  if (text.split(/\s+/).length < 2) return { kind: "help" };
  return { kind: "ask", business, question: text.slice(0, 1000) };
}
