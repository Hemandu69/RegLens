import { NextResponse } from "next/server";

import { currentCaller } from "@/auth";
import { api, ApiError } from "@/lib/api";
import { crossSite, sameOrigin } from "@/lib/request";

/** The contact form posts here; this server signs the call so only the web app can use /contact. */
export async function POST(request: Request) {
  if (!sameOrigin(request)) return crossSite();
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Send the message as JSON." }, { status: 400 });
  }
  try {
    const caller = (await currentCaller()) ?? "anonymous";
    await api("/contact", { method: "POST", body, caller });
    return NextResponse.json({ status: "received" }, { status: 202 });
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    const detail =
      status === 422
        ? "Check your email address, and write at least a sentence."
        : err instanceof ApiError
          ? err.message
          : "Couldn't send right now. Try again in a minute.";
    return NextResponse.json({ detail }, { status });
  }
}
