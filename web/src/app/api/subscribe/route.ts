import { NextResponse } from "next/server";

import { api, ApiError } from "@/lib/api";
import { crossSite, sameOrigin } from "@/lib/request";

/** The digest sign-up form posts here; the API sends a confirmation email (double opt-in). */
export async function POST(request: Request) {
  if (!sameOrigin(request)) return crossSite();
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Send JSON." }, { status: 400 });
  }
  try {
    await api("/digest/subscribe", { method: "POST", body, caller: "anonymous" });
    return NextResponse.json({ status: "check_your_inbox" }, { status: 202 });
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    const detail = status === 422 ? "Check the email address." : "Couldn't sign you up right now. Try again in a minute.";
    return NextResponse.json({ detail }, { status });
  }
}
