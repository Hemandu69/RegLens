import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { api } from "@/lib/api";
import { SITE_URL } from "@/lib/site";
import type { DocumentSummary } from "@/lib/types";

/** Public pages and every document RegLens answers from (repealed ones included: their
 *  pages say so, and people search for old directions too). */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const pages: MetadataRoute.Sitemap = [
    { url: `${SITE_URL}/`, changeFrequency: "daily", priority: 1 },
    { url: `${SITE_URL}/digest`, changeFrequency: "daily", priority: 0.8 },
    { url: `${SITE_URL}/coverage`, changeFrequency: "weekly", priority: 0.7 },
  ];
  await connection(); // built per request, never frozen at build time
  const docs = await api<DocumentSummary[]>("/documents", { caller: "anonymous" }).catch(() => []);
  return [
    ...pages,
    ...docs.map((d) => ({
      url: `${SITE_URL}/documents/${d.id}`,
      changeFrequency: "weekly" as const,
      priority: d.withdrawn_on ? 0.3 : 0.6,
    })),
  ];
}
