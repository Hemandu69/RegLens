/*
  Guards for the browser-facing POST routes under /app/api. Server-only (uses the secret).
*/
import { createHash } from "node:crypto";

import { NextResponse } from "next/server";

/** True unless the request plainly came from another site (a cross-site form or script).
 *  Browsers send Origin on POST; without it, Sec-Fetch-Site still tells us. */
export function sameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return request.headers.get("sec-fetch-site") !== "cross-site";
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

export function crossSite(): NextResponse {
  return NextResponse.json({ detail: "Cross-site requests aren't accepted." }, { status: 403 });
}

/** A salted hash of the visitor's address for rate limits: the API counts questions per
 *  visitor without ever receiving the address. On Vercel, x-forwarded-for is set by the edge. */
export function clientKey(request: Request): string | undefined {
  const ip =
    request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || request.headers.get("x-real-ip") || "";
  const salt = process.env.INTERNAL_API_SECRET;
  if (!ip || !salt) return undefined;
  return createHash("sha256").update(`${salt}|ip|${ip}`).digest("base64url").slice(0, 24);
}
