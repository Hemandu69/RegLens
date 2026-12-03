/** A link to somewhere outside RegLens (RBI's pages and PDFs), or undefined. These addresses
 *  come from scraped feeds: only http(s) is ever rendered, so a "javascript:" URL can't run. */
export function externalHref(url: string | null | undefined): string | undefined {
  return url && /^https?:\/\//i.test(url.trim()) ? url : undefined;
}
