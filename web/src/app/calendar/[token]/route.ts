import { apiRaw } from "@/lib/api";

/** The team calendar for Google / Outlook / Apple Calendar. The token in the URL is the key:
 *  calendar apps can't sign in. Served at /calendar/<token>.ics. */
export async function GET(_request: Request, { params }: { params: Promise<{ token: string }> }) {
  const token = (await params).token.replace(/\.ics$/, "");
  if (!/^[A-Za-z0-9_-]{8,200}\.[0-9a-f]{32}$/.test(token)) return new Response("Not found", { status: 404 });
  const res = await apiRaw(`/calendar/${token}`, { caller: "system" });
  if (!res.ok) return new Response("Not found", { status: 404 });
  return new Response(await res.text(), {
    headers: {
      "content-type": "text/calendar; charset=utf-8",
      "content-disposition": 'inline; filename="reglens.ics"',
      "cache-control": "private, max-age=900",
    },
  });
}
