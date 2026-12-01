/** Word-level redline between two versions of a paragraph (longest common subsequence).
 *  Paragraphs are short, so the quadratic table is small; very long texts fall back to
 *  "all removed, all added" rather than spending seconds on a diff. */
export type Segment = { op: "same" | "del" | "ins"; text: string };

const MAX_TOKENS = 1500;

function tokens(text: string): string[] {
  return text.split(/(\s+)/).filter((t) => t !== "");
}

export function redline(before: string, after: string): Segment[] {
  const a = tokens(before);
  const b = tokens(after);
  if (a.length > MAX_TOKENS || b.length > MAX_TOKENS) {
    return [
      { op: "del", text: before },
      { op: "ins", text: after },
    ];
  }
  // lcs[i][j] = length of the LCS of a[i:] and b[j:]
  const lcs: Uint16Array[] = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  const out: Segment[] = [];
  const push = (op: Segment["op"], text: string) => {
    const last = out[out.length - 1];
    if (last && last.op === op) last.text += text;
    else out.push({ op, text });
  };
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      push("same", a[i]);
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      push("del", a[i++]);
    } else {
      push("ins", b[j++]);
    }
  }
  while (i < a.length) push("del", a[i++]);
  while (j < b.length) push("ins", b[j++]);
  return out;
}

/** Counts for a one-line summary: words removed and added. */
export function changeSize(segments: Segment[]): { removed: number; added: number } {
  const words = (t: string) => t.split(/\s+/).filter(Boolean).length;
  return {
    removed: segments.filter((s) => s.op === "del").reduce((n, s) => n + words(s.text), 0),
    added: segments.filter((s) => s.op === "ins").reduce((n, s) => n + words(s.text), 0),
  };
}
