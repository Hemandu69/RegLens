import type { AskResult, Source } from "@/lib/types";

export type Stage = "searching" | "drafting" | "checking";

/** Ask RegLens and follow the answer as it is made (Server-Sent Events from /api/ask/stream):
 *  the paragraphs found first, then the checked answer. Falls back to /api/ask where the
 *  browser can't stream. Shared by the ask box and the chat. */
export async function askStreaming(
  body: { question: string; as_of?: string | null; business_type?: string | null },
  on: {
    sources?: (sources: Source[]) => void;
    stage?: (stage: Stage) => void;
    answer: (result: AskResult) => void;
    error: (message: string) => void;
  },
): Promise<void> {
  const payload = JSON.stringify(body);
  const headers = { "content-type": "application/json" };
  try {
    const res = await fetch("/api/ask/stream", { method: "POST", headers, body: payload });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      on.error(data.detail ?? "RegLens couldn't answer that.");
      return;
    }
    if (!res.body) {
      const plain = await fetch("/api/ask", { method: "POST", headers, body: payload });
      const data = await plain.json();
      if (plain.ok) on.answer(data as AskResult);
      else on.error(data.detail ?? "RegLens couldn't answer that.");
      return;
    }
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let cut: number;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const event = /^event: (.*)$/m.exec(block)?.[1];
        const data = JSON.parse(/^data: (.*)$/m.exec(block)?.[1] ?? "{}");
        if (event === "sources") {
          on.sources?.(data as Source[]);
          on.stage?.("drafting");
        } else if (event === "drafting" || event === "checking") {
          on.stage?.(event);
        } else if (event === "answer") {
          on.answer(data as AskResult);
          return;
        } else if (event === "error") {
          on.error(data.detail ?? "RegLens couldn't answer that.");
          return;
        }
      }
    }
    on.error("The answer was cut off. Try again.");
  } catch {
    on.error("RegLens isn't reachable right now. Try again in a minute.");
  }
}
