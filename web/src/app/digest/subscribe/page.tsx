import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { DigestSignup } from "@/components/DigestSignup";
import { api, ApiError } from "@/lib/api";

export const metadata: Metadata = { title: "Weekly digest", robots: { index: false } };

const TOKEN = /^[A-Za-z0-9_-]{16,64}$/;

// Links in emails only open this page; confirming and unsubscribing need a button press, so a
// mail scanner that follows links can't sign anyone up or out.
async function confirm(form: FormData) {
  "use server";
  const token = String(form.get("token") ?? "");
  try {
    await api("/digest/confirm", { method: "POST", body: { token }, caller: "anonymous" });
    redirect("/digest/subscribe?done=confirmed");
  } catch (err) {
    if (err instanceof ApiError) redirect("/digest/subscribe?done=expired");
    throw err;
  }
}

async function unsubscribe(form: FormData) {
  "use server";
  const token = String(form.get("token") ?? "");
  await api("/digest/unsubscribe", { method: "POST", body: { token }, caller: "anonymous" });
  redirect("/digest/subscribe?done=unsubscribed");
}

export default function SubscribePage({ searchParams }: PageProps<"/digest/subscribe">) {
  return (
    <div className="mx-auto max-w-3xl px-5 pt-10 sm:px-8">
      <Suspense fallback={null}>
        <View searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function View({ searchParams }: Pick<PageProps<"/digest/subscribe">, "searchParams">) {
  const sp = await searchParams;
  const pick = (k: string) => (typeof sp[k] === "string" && TOKEN.test(sp[k] as string) ? (sp[k] as string) : null);
  const confirmToken = pick("confirm");
  const stopToken = pick("unsubscribe");
  const done = typeof sp.done === "string" ? sp.done : null;
  const button = "rounded-xl bg-stamp px-5 py-2.5 font-semibold text-white hover:bg-stamp-deep";

  if (done === "confirmed")
    return <Note title="You're subscribed">The first digest arrives on the next Monday with news. <Link href="/digest" className="text-guilloche underline underline-offset-4">See this week so far</Link>.</Note>;
  if (done === "unsubscribed") return <Note title="You're unsubscribed">You won&rsquo;t get the digest again. Your address has been deleted.</Note>;
  if (done === "expired") return <Note title="That link no longer works">It may have been used to unsubscribe. Sign up again below.</Note>;
  if (confirmToken)
    return (
      <form action={confirm}>
        <input type="hidden" name="token" value={confirmToken} />
        <h1 className="text-3xl font-extrabold tracking-[-0.02em]">Start the weekly digest?</h1>
        <p className="mt-3 text-ink-soft">One email on Mondays with the RBI rule changes RegLens tracked last week.</p>
        <button type="submit" className={`mt-5 ${button}`}>Confirm</button>
      </form>
    );
  if (stopToken)
    return (
      <form action={unsubscribe}>
        <input type="hidden" name="token" value={stopToken} />
        <h1 className="text-3xl font-extrabold tracking-[-0.02em]">Stop the weekly digest?</h1>
        <p className="mt-3 text-ink-soft">Your address is deleted straight away.</p>
        <button type="submit" className={`mt-5 ${button}`}>Unsubscribe</button>
      </form>
    );
  return <DigestSignup />;
}

function Note({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div role="status">
      <h1 className="text-3xl font-extrabold tracking-[-0.02em]">{title}</h1>
      <p className="mt-3 text-ink-soft">{children}</p>
    </div>
  );
}
