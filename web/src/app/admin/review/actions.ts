"use server";

import { revalidatePath } from "next/cache";

import { currentCaller } from "@/auth";
import { api, ApiError } from "@/lib/api";

type Result = { ok: true; message?: string } | { ok: false; message: string };

async function call(path: string, body: unknown): Promise<Result> {
  const caller = await currentCaller();
  if (!caller) return { ok: false, message: "Sign in first." };
  try {
    const res = await api<Record<string, unknown>>(path, { method: "POST", body, caller });
    revalidatePath("/admin/review");
    const outcome = typeof res.outcome === "string" ? res.outcome : undefined;
    return { ok: true, message: outcome };
  } catch (err) {
    return { ok: false, message: err instanceof ApiError ? err.message : "Couldn't save. Try again." };
  }
}

export type ObligationFields = {
  actor?: string;
  action?: string;
  deadline_text?: string | null;
  applies_to?: string[];
};

/** Approve (optionally with corrections), edit only, or reject with a reason. */
export async function decideObligation(
  id: number,
  decision: "approve" | "reject" | "edit",
  note?: string,
  fields?: ObligationFields,
): Promise<Result> {
  return call(`/admin/review/obligations/${id}`, { decision, note: note || null, fields: fields ?? null });
}

export async function decideObligations(ids: number[], decision: "approve" | "reject", note?: string): Promise<Result> {
  return call("/admin/review/obligations/bulk", { ids, decision, note: note || null });
}

export async function decideAmendment(
  id: number,
  decision: "approve" | "reject" | "edit",
  note?: string,
  newText?: string,
): Promise<Result> {
  return call(`/admin/review/amendments/${id}`, {
    decision,
    note: note || null,
    fields: newText !== undefined ? { new_text: newText } : null,
  });
}

export async function confirmDocument(id: number, appliesTo: string[]): Promise<Result> {
  return call(`/admin/review/documents/${id}`, { applies_to: appliesTo });
}

/** Everything the queue shows for a filter, on every page. `expected` is the total the reviewer saw. */
export async function decideAllMatching(
  filter: { document_id: number | null; chapter: string | null },
  decision: "approve" | "reject",
  expected: number,
  note?: string,
): Promise<Result> {
  return call("/admin/review/obligations/matching", { ...filter, decision, expected, note: note || null });
}

/** Send one approval batch back to the review queue. `expected` is the count the admin saw. */
export async function reopenBatch(batch: { start: string; end: string; reviewer_id: string | null }, expected: number): Promise<Result> {
  return call("/admin/review/approvals/reopen", { ...batch, expected });
}

export async function decideChapter(
  documentId: number,
  chapter: string,
  decision: "approve" | "reject",
  expected: number,
  note?: string,
): Promise<Result> {
  return call("/admin/review/obligations/chapter", { document_id: documentId, chapter, decision, expected, note: note || null });
}
