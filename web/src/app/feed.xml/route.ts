import { connection } from "next/server";

import { api } from "@/lib/api";
import { SITE_URL } from "@/lib/site";
import type { DocumentSummary } from "@/lib/types";

const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** RSS: the RBI documents RegLens reads, newest first, with repeals marked. */
export async function GET() {
  await connection();
  const docs = await api<DocumentSummary[]>("/documents", { caller: "anonymous" }).catch(() => []);
  const items = docs
    .filter((d) => d.issued_on)
    .slice(0, 40)
    .map((d) => {
      const link = `${SITE_URL}/documents/${d.id}`;
      const note = d.withdrawn_on ? ` Repealed by RBI on ${d.withdrawn_on}.` : "";
      return `    <item>
      <title>${esc(d.title)}</title>
      <link>${link}</link>
      <guid isPermaLink="true">${link}</guid>
      <pubDate>${new Date(`${d.issued_on}T00:00:00+05:30`).toUTCString()}</pubDate>
      <description>${esc(`${d.ref_no ?? d.doc_type}: ${d.paragraphs} paragraphs RegLens can cite.${note}`)}</description>
    </item>`;
    })
    .join("\n");
  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>RegLens: RBI directions</title>
    <link>${SITE_URL}/</link>
    <atom:link href="${SITE_URL}/feed.xml" rel="self" type="application/rss+xml" />
    <description>The RBI directions RegLens reads and answers from, newest first. A research assistant, not legal advice.</description>
    <language>en-IN</language>
${items}
  </channel>
</rss>`;
  return new Response(xml, {
    headers: { "content-type": "application/rss+xml; charset=utf-8", "cache-control": "public, max-age=3600" },
  });
}
