import { changeSize, redline } from "@/lib/redline";

/** What changed between two versions: removed words struck through, added words highlighted. */
export function Redline({ before, after }: { before: string; after: string }) {
  const segments = redline(before, after);
  const { removed, added } = changeSize(segments);
  return (
    <details className="group mt-2">
      <summary className="cursor-pointer list-none text-sm font-medium text-guilloche underline decoration-1 underline-offset-4">
        What changed from the previous version
        <span className="ml-2 font-sans text-[0.78rem] font-normal text-ink-faint no-underline">
          {removed} {removed === 1 ? "word" : "words"} out, {added} in
        </span>
      </summary>
      <p className="reading mt-2 whitespace-pre-line rounded-lg border border-rule bg-paper px-3 py-2.5 text-[0.92rem] leading-relaxed text-ink [overflow-wrap:anywhere]">
        {segments.map((s, i) =>
          s.op === "same" ? (
            <span key={i}>{s.text}</span>
          ) : s.op === "del" ? (
            <del key={i} className="bg-redtape/10 text-redtape decoration-redtape/70">
              {s.text}
            </del>
          ) : (
            <ins key={i} className="bg-highlight/50 text-ink no-underline">
              {s.text}
            </ins>
          ),
        )}
      </p>
      <p className="mt-1 font-sans text-[0.75rem] text-ink-faint">
        <del className="text-redtape">Struck through</del>: removed. <ins className="bg-highlight/50 no-underline">Highlighted</ins>: added.
      </p>
    </details>
  );
}
