"use server";

import { currentCaller } from "@/auth";
import { api, ApiError } from "@/lib/api";
import type { TrackerItem, TrackerPatch } from "@/lib/types";

/** Saves one tracker row. Runs on the server, so the API secret never reaches the browser. */
export async function saveObligation(
  obligationId: number,
  patch: TrackerPatch,
): Promise<{ ok: true; item: TrackerItem } | { ok: false; message: string }> {
  const caller = await currentCaller();
  if (!caller?.org) return { ok: false, message: "Sign in and choose an organisation first." };
  try {
    const item = await api<TrackerItem>(`/orgs/${caller.org}/obligations/${obligationId}`, {
      method: "PUT",
      body: patch,
      caller,
    });
    return { ok: true, item };
  } catch (err) {
    return { ok: false, message: err instanceof ApiError ? err.message : "Couldn't save. Try again." };
  }
}
