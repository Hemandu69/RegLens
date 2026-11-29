import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { api, ApiError } from "@/lib/api";
import { HealthView, type Health } from "@/components/HealthView";

export const metadata: Metadata = { title: "Health" };

export default function AdminPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        Is RegLens keeping up?
      </h1>
      <p className="mt-3 max-w-[40rem] text-ink-soft">
        Imports, review queues, the search index and answering, at a glance.
        Counts only: no question text or organisation data appears here.
      </p>
      <Suspense
        fallback={
          <div
            className="mt-8 flex items-center gap-3 text-ink-soft"
            role="status"
          >
            <Seal size={36} className="turning text-guilloche" /> Checking…
          </div>
        }
      >
        <Dashboard />
      </Suspense>
    </div>
  );
}

async function Dashboard() {
  const session = await getSession();
  if (!session?.uid) redirect("/signin");
  let h: Health;
  try {
    h = await api<Health>("/admin/health", {
      caller: { uid: session.uid, org: session.org ?? null },
    });
  } catch (err) {
    if (err instanceof ApiError && err.status === 403) {
      return (
        <p className="redtape-edge mt-8 max-w-xl rounded-r-lg px-4 py-3">
          This page is for RegLens admins. Add your email to ADMIN_EMAILS on the
          API to see it.
        </p>
      );
    }
    throw err;
  }
  return <HealthView h={h} />;
}
