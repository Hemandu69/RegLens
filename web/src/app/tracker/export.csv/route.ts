import { getSession } from "@/auth";
import { api } from "@/lib/api";
import { toCsv } from "@/lib/csv";
import { SITE_URL } from "@/lib/site";
import { BUSINESS_TYPES, TRACKER_STATUSES, type Org, type Tracker } from "@/lib/types";

/** The organisation's tracker as CSV, for auditors and boards. Members only. */
export async function GET() {
  const session = await getSession();
  if (!session?.uid || !session.org) {
    return new Response("Sign in and choose an organisation first.", { status: 401 });
  }
  const caller = { uid: session.uid, org: session.org };
  const [tracker, org] = await Promise.all([
    api<Tracker>(`/orgs/${session.org}/obligations`, { caller }),
    api<Org>(`/orgs/${session.org}`, { caller }),
  ]);
  const status = (s: string) => TRACKER_STATUSES.find((t) => t.value === s)?.label ?? s;
  const types = (ts: string[]) =>
    ts.length ? ts.map((t) => BUSINESS_TYPES.find((b) => b.value === t)?.label ?? t).join("; ") : "Every regulated entity";
  const rows = tracker.items.map((i) => [
    status(i.status),
    i.actor,
    i.action,
    i.deadline_text ?? "",
    i.document_title,
    i.ref_no ?? "",
    i.para_no,
    `${SITE_URL}/documents/${i.document_id}?para=${i.current_paragraph_id ?? i.paragraph_id}`,
    types(i.applies_to),
    i.owner_name ?? "",
    i.notes ?? "",
    i.paragraph_changed ? "Yes: re-check against the current wording" : "No",
    i.updated_at ?? "",
  ]);
  const csv = toCsv(
    ["Status", "Who must act", "What they must do", "Deadline", "Direction", "Reference", "Paragraph",
     "Paragraph link", "Applies to", "Owner", "Notes", "Paragraph changed since review", "Last updated"],
    rows,
  );
  const day = new Date().toISOString().slice(0, 10);
  const slug = org.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "organisation";
  return new Response(csv, {
    headers: {
      "content-type": "text/csv; charset=utf-8",
      "content-disposition": `attachment; filename="reglens-tracker-${slug}-${day}.csv"`,
      "cache-control": "no-store",
    },
  });
}
