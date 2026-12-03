import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { TiedFile } from "@/components/Illustrations";
import { CalendarLink } from "@/components/CalendarLink";
import { TrackerBoard } from "@/components/TrackerBoard";
import { api } from "@/lib/api";
import { SITE_URL } from "@/lib/site";
import { BUSINESS_TYPES, type Org, type Tracker } from "@/lib/types";

export const metadata: Metadata = { title: "Tracker" };

export default function TrackerPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <Suspense
        fallback={
          <div className="mt-8 flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Opening the tracker…
          </div>
        }
      >
        <Board />
      </Suspense>
    </div>
  );
}

async function Board() {
  const session = await getSession();
  if (!session?.uid) redirect("/signin");
  if (!session.org) redirect("/org");
  const caller = { uid: session.uid, org: session.org };
  const [tracker, org, cal] = await Promise.all([
    api<Tracker>(`/orgs/${session.org}/obligations`, { caller }),
    api<Org>(`/orgs/${session.org}`, { caller }),
    api<{ token: string }>(`/orgs/${session.org}/calendar-link`, { caller }).catch(() => null),
  ]);
  const types = tracker.business_types
    .map((t) => BUSINESS_TYPES.find((b) => b.value === t)?.label.toLowerCase() ?? t)
    .join(", ");

  return (
    <>
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        What {org.name} has to do
      </h1>
      <p className="mt-3 max-w-[40rem] leading-relaxed text-ink-soft">
        {types ? (
          <>Obligations from the RBI directions that bind every regulated entity, plus those for {types}. </>
        ) : (
          <>
            Every approved obligation. <Link href="/org" className="text-guilloche underline decoration-1 underline-offset-4">Set your business type</Link> to hide the ones that don&rsquo;t apply.{" "}
          </>
        )}
        Each one was checked by a reviewer against its paragraph. Notes stay inside your
        organisation and are never sent to an AI model.
      </p>
      {tracker.items.length > 0 && (
        <div className="mt-5 flex flex-wrap items-center gap-3 text-sm">
          <Link href="/tracker/report" className="rounded-lg border border-ink/20 px-3.5 py-1.5 font-semibold hover:border-stamp hover:text-stamp">
            Report for auditors
          </Link>
          <a href="/tracker/export.csv" className="rounded-lg border border-ink/20 px-3.5 py-1.5 font-semibold hover:border-stamp hover:text-stamp">
            Download CSV
          </a>
          {cal && <CalendarLink url={`${SITE_URL}/calendar/${cal.token}.ics`} />}
        </div>
      )}
      {tracker.items.length === 0 ? (
        <div className="mt-12 flex flex-col items-start gap-6 sm:flex-row sm:items-center">
          <TiedFile className="h-36 w-56" />
          <p className="max-w-sm text-ink-soft">
            No obligations have been approved for your business yet. They appear here once
            they&rsquo;re reviewed.
          </p>
        </div>
      ) : (
        <TrackerBoard initial={tracker.items} members={org.members} />
      )}
    </>
  );
}
