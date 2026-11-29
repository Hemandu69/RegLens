import { NextResponse } from "next/server";

import { currentCaller } from "@/auth";
import { api, ApiError } from "@/lib/api";
import type { AskResult } from "@/lib/types";

/** The browser posts here; this server adds who is asking and calls the RegLens API. */
export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Send the question as JSON." }, { status: 400 });
  }
  try {
    const caller = (await currentCaller()) ?? "anonymous";
    const result = await api<AskResult>("/ask", { method: "POST", body, caller });
    return NextResponse.json(result);
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    const detail = err instanceof ApiError ? err.message : "Something went wrong on our side.";
    return NextResponse.json({ detail }, { status });
  }
}
