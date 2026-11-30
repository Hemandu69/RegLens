import { NextResponse } from "next/server";

import { api, ApiError } from "@/lib/api";
import { crossSite, sameOrigin } from "@/lib/request";

/** The Share button posts here; the API checks the share key that came with the answer. */
export async function POST(request: Request) {
  if (!sameOrigin(request)) return crossSite();
  let body: { answer_id?: unknown; key?: unknown };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Send JSON." }, { status: 400 });
  }
  const id = Number(body.answer_id);
  if (!Number.isInteger(id) || id <= 0 || typeof body.key !== "string") {
    return NextResponse.json({ detail: "Missing answer." }, { status: 400 });
  }
  try {
    const out = await api<{ token: string }>(`/answers/${id}/share`, {
      method: "POST",
      body: { key: body.key },
      caller: "anonymous",
    });
    return NextResponse.json(out);
  } catch (err) {
    const status = err instanceof ApiError ? err.status : 500;
    return NextResponse.json({ detail: err instanceof ApiError ? err.message : "Couldn't share." }, { status });
  }
}
