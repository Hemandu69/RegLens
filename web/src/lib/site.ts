/** The public address of the site, for links in feeds, sitemaps and share previews.
 *  SITE_URL wins; on Vercel the production domain is known without any setting. */
export const SITE_URL = (
  process.env.SITE_URL ??
  (process.env.VERCEL_PROJECT_PRODUCTION_URL
    ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`
    : "http://localhost:3000")
).replace(/\/$/, "");
