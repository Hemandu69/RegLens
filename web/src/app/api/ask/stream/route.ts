import { NextResponse } from "next/server";

import { currentCaller } from "@/auth";
import { apiStream, ApiError } from "@/lib/api";
import { clientKey, crossSite, sameOrigin } from "@/lib/request";

/** Streams /ask progress to the browser: sources, drafting, checking, then the checked answer. */
export async function POST(request: Request) {
  if (!sameOrigin(request)) return crossSite();
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Send the question as JSON." }, { status: 400 });
  }
  try {
    const caller = (await currentCaller()) ?? "anonymous";
    const res = await apiStream("/ask/stream", { body, caller, client: clientKey(request) });
    if (!res.ok || !res.body) {
      const data = await res.json().catch(() => ({}));
      return NextResponse.json({ detail: data.detail ?? "RegLens couldn't answer that." }, { status: res.status });
    }
    return new Response(res.body, {
      headers: { "content-type": "text/event-stream; charset=utf-8", "cache-control": "no-store", "x-accel-buffering": "no" },
    });
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    return NextResponse.json({ detail: err instanceof ApiError ? err.message : "Something went wrong on our side." }, { status });
  }
}
