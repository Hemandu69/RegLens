import { NextResponse } from "next/server";

import { api } from "@/lib/api";
import { crossSite, sameOrigin } from "@/lib/request";

/** Asks the API to prepare a topic's requirements while the person pastes their policy. */
export async function POST(request: Request) {
  if (!sameOrigin(request)) return crossSite();
  const body = await request.json().catch(() => ({}));
  await api("/gap-check/warm", { method: "POST", body }).catch(() => null);
  return NextResponse.json({ status: "ok" }, { status: 202 });
}
