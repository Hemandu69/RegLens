import type { MetadataRoute } from "next";

import { SITE_URL } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      // Private or per-person pages: nothing for a search engine there.
      disallow: ["/api/", "/org", "/tracker", "/history", "/admin", "/signin", "/digest/subscribe", "/following", "/calendar"],
    },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
