import { NextResponse } from "next/server";

import { currentCaller } from "@/auth";
import { api, ApiError } from "@/lib/api";
import { clientKey, crossSite, sameOrigin } from "@/lib/request";

/** The gap check form posts here. The policy goes to the RegLens API only: never stored. */
export async function POST(request: Request) {
  if (!sameOrigin(request)) return crossSite();
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Send JSON." }, { status: 400 });
  }
  try {
    const caller = (await currentCaller()) ?? "anonymous";
    return NextResponse.json(await api("/gap-check", { method: "POST", body, caller, client: clientKey(request) }));
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    const detail =
      status === 422 ? "Paste at least a few sentences of the policy (200 characters or more)." : err instanceof ApiError ? err.message : "Couldn't check right now.";
    return NextResponse.json({ detail }, { status });
  }
}
