import { NextResponse } from "next/server";

import { currentCaller } from "@/auth";
import { api, ApiError } from "@/lib/api";
import { crossSite, sameOrigin } from "@/lib/request";

/** Follow (POST {document_id, para_no}) or unfollow (DELETE ?id=) for the signed-in person. */
async function call(request: Request, method: "POST" | "DELETE") {
  if (!sameOrigin(request)) return crossSite();
  const caller = await currentCaller();
  if (!caller) return NextResponse.json({ detail: "Sign in to follow paragraphs." }, { status: 401 });
  try {
    if (method === "POST") {
      const body = await request.json().catch(() => ({}));
      return NextResponse.json(await api("/me/watches", { method, body, caller }));
    }
    const id = Number(new URL(request.url).searchParams.get("id"));
    if (!Number.isInteger(id) || id <= 0) return NextResponse.json({ detail: "Missing id." }, { status: 400 });
    return NextResponse.json(await api(`/me/watches/${id}`, { method, caller }));
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    return NextResponse.json({ detail: err instanceof ApiError ? err.message : "Couldn't save." }, { status });
  }
}

export const POST = (request: Request) => call(request, "POST");
export const DELETE = (request: Request) => call(request, "DELETE");
