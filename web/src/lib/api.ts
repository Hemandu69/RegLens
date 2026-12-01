/*
  Server-side client for the RegLens API (FastAPI). Never import from a client component:
  it signs requests with INTERNAL_API_SECRET, which must never reach a browser.

  Token format (mirrors api/src/reglens_api/auth.py):
    base64url(json payload) + "." + base64url(HMAC-SHA256(secret, that first part))
*/
import { createHmac } from "node:crypto";

import { connection } from "next/server";

const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

// "anonymous" is a visitor who isn't signed in: still signed, so the API knows the call came
// through this server (REQUIRE_SIGNED_REQUESTS). null sends no token at all.
export type Caller = { uid: string; org: string | null } | "system" | "anonymous" | null;

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function b64url(data: Buffer | string): string {
  return Buffer.from(data).toString("base64url");
}

function sign(caller: Caller, client?: string): string | null {
  if (caller === null) return null;
  const secret = process.env.INTERNAL_API_SECRET;
  if (!secret) throw new ApiError(503, "INTERNAL_API_SECRET is not set for the web app");
  const exp = Math.floor(Date.now() / 1000) + 120;
  const payload =
    caller === "system"
      ? { sys: true, exp }
      : caller === "anonymous"
        ? { anon: true, exp }
        : { sub: caller.uid, org: caller.org, exp };
  if (client) Object.assign(payload, { cl: client }); // hashed visitor id, for rate limits
  const body = b64url(JSON.stringify(payload));
  const mac = b64url(createHmac("sha256", secret).update(body).digest());
  return `${body}.${mac}`;
}

/** A GET whose body isn't JSON (a calendar file): returns the raw response. */
export async function apiRaw(path: string, { caller = "anonymous" }: { caller?: Caller } = {}): Promise<Response> {
  await connection();
  const token = sign(caller);
  try {
    return await fetch(`${API_URL}${path}`, { headers: token ? { "x-reglens-user": token } : {}, cache: "no-store" });
  } catch {
    throw new ApiError(503, "The RegLens API isn't reachable. Is it running?");
  }
}

/** A streamed call (Server-Sent Events): returns the raw response for the caller to pipe. */
export async function apiStream(
  path: string,
  { body, caller = "anonymous", client }: { body?: unknown; caller?: Caller; client?: string } = {},
): Promise<Response> {
  await connection();
  const headers: Record<string, string> = { accept: "text/event-stream", "content-type": "application/json" };
  const token = sign(caller, client);
  if (token) headers["x-reglens-user"] = token;
  try {
    return await fetch(`${API_URL}${path}`, { method: "POST", headers, body: JSON.stringify(body ?? {}), cache: "no-store" });
  } catch {
    throw new ApiError(503, "The RegLens API isn't reachable. Is it running?");
  }
}

export async function api<T>(
  path: string,
  {
    method = "GET",
    body,
    caller = "anonymous",
    client,
  }: { method?: string; body?: unknown; caller?: Caller; client?: string } = {},
): Promise<T> {
  // Every call is per request (signed with a fresh expiry; answers depend on today), so
  // nothing from the API is ever frozen into a prerendered page.
  await connection();
  const headers: Record<string, string> = { accept: "application/json" };
  const token = sign(caller, client);
  if (token) headers["x-reglens-user"] = token;
  if (body !== undefined) headers["content-type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "The RegLens API isn't reachable. Is it running?");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}
