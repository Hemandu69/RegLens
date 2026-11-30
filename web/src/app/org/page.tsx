import type { Metadata } from "next";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession, signOut, unstable_update } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { LensMascot } from "@/components/Illustrations";
import { api, ApiError } from "@/lib/api";
import { BUSINESS_TYPES, type Me, type Org } from "@/lib/types";

export const metadata: Metadata = { title: "Organisation" };

export default function OrgPage({ searchParams }: PageProps<"/org">) {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <Suspense
        fallback={
          <div className="flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Loading…
          </div>
        }
      >
        <OrgView searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function caller() {
  const session = await getSession();
  if (!session?.uid) redirect("/signin");
  return { uid: session.uid, org: session.org ?? null };
}

async function createOrg(form: FormData) {
  "use server";
  const c = await caller();
  const name = String(form.get("name") ?? "").trim();
  const types = form.getAll("business_types").map(String);
  let org: Org;
  try {
    org = await api<Org>("/orgs", { method: "POST", body: { name, business_types: types }, caller: c });
  } catch (err) {
    redirect(`/org?error=${encodeURIComponent(err instanceof ApiError ? err.message : "Couldn't create it.")}`);
  }
  await unstable_update({ org: org.org_id } as never);
  revalidatePath("/org");
  redirect("/org");
}

async function joinOrg(form: FormData) {
  "use server";
  const c = await caller();
  let org: Org;
  try {
    org = await api<Org>("/orgs/join", {
      method: "POST",
      body: { invite_code: String(form.get("invite_code") ?? "").trim() },
      caller: c,
    });
  } catch (err) {
    redirect(`/org?error=${encodeURIComponent(err instanceof ApiError ? err.message : "Couldn't join.")}`);
  }
  await unstable_update({ org: org.org_id } as never);
  redirect("/org");
}

async function switchOrg(form: FormData) {
  "use server";
  await caller();
  await unstable_update({ org: String(form.get("org_id")) } as never);
  redirect("/org");
}

async function rotateInvite(form: FormData) {
  "use server";
  const c = await caller();
  await api<Org>(`/orgs/${String(form.get("org_id"))}/invite`, { method: "POST", caller: c });
  revalidatePath("/org");
  redirect("/org");
}

async function setTypes(form: FormData) {
  "use server";
  const c = await caller();
  try {
    await api<Org>(`/orgs/${String(form.get("org_id"))}`, {
      method: "PATCH",
      body: { business_types: form.getAll("business_types").map(String) },
      caller: c,
    });
  } catch (err) {
    redirect(`/org?error=${encodeURIComponent(err instanceof ApiError ? err.message : "Couldn't save.")}`);
  }
  revalidatePath("/org");
  redirect("/org");
}

async function setSigninEmails(form: FormData) {
  "use server";
  const c = await caller();
  await api<Me>("/me/signin-emails", { method: "PUT", body: { enabled: form.get("enabled") === "on" }, caller: c });
  revalidatePath("/org");
  redirect("/org");
}

async function inviteByEmail(form: FormData) {
  "use server";
  const c = await caller();
  const email = String(form.get("email") ?? "").trim();
  let note: string;
  try {
    await api(`/orgs/${String(form.get("org_id"))}/invites`, { method: "POST", body: { email }, caller: c });
    note = `invited=${encodeURIComponent(email)}`;
  } catch (err) {
    note = `error=${encodeURIComponent(err instanceof ApiError ? err.message : "Couldn't send the invitation.")}`;
  }
  redirect(`/org?${note}`);
}

async function setDigest(form: FormData) {
  "use server";
  const c = await caller();
  await api<Me>("/me/digest", { method: "PUT", body: { enabled: form.get("enabled") === "on" }, caller: c });
  revalidatePath("/org");
  redirect("/org");
}

async function OrgView({ searchParams }: Pick<PageProps<"/org">, "searchParams">) {
  const sp = await searchParams;
  const code = typeof sp.code === "string" && /^[A-Za-z0-9_-]{6,64}$/.test(sp.code) ? sp.code : "";
  const session = await getSession();
  if (!session?.uid) redirect(code ? `/signin?code=${code}` : "/signin");
  const c = { uid: session.uid, org: session.org ?? null };
  const error = typeof sp.error === "string" ? sp.error : null;
  const invited = typeof sp.invited === "string" ? sp.invited : null;
  const me = await api<Me>("/me", { caller: c });
  const current = me.organisations.find((o) => o.org_id === c.org) ?? me.organisations[0];
  const org = current ? await api<Org>(`/orgs/${current.org_id}`, { caller: { ...c, org: current.org_id } }) : null;

  return (
    <>
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        {org ? org.name : "Set up your organisation"}
      </h1>
      {error && (
        <p role="alert" className="redtape-edge mt-5 max-w-xl rounded-r-lg px-4 py-3">
          {error}
        </p>
      )}
      {invited && (
        <p role="status" className="mt-5 max-w-xl rounded-lg border border-guilloche/40 bg-sheet px-4 py-3 text-ink">
          Invitation sent to <strong>{invited}</strong>. They&rsquo;ll get the code and a link to join.
        </p>
      )}
      {code && (
        <p role="status" className="mt-5 max-w-xl rounded-lg border border-stamp/40 bg-sheet px-4 py-3 text-ink">
          You were invited to an organisation. The code is filled in below: press <strong>Join</strong>.
        </p>
      )}

      {org ? (
        <div className="mt-8 grid items-start gap-10 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <section aria-labelledby="members" className="rounded-2xl border border-ink/10 bg-sheet p-6 sm:p-8">
            <h2 id="members" className="text-lg font-bold">
              Members
            </h2>
            <ul className="mt-3 divide-y divide-rule">
              {org.members.map((m) => (
                <li key={m.user_id} className="flex items-baseline justify-between gap-4 py-3">
                  <span>
                    <span className="font-medium">{m.name ?? m.email}</span>
                    {m.name && <span className="block text-sm text-ink-soft">{m.email}</span>}
                  </span>
                  <span className="text-sm capitalize text-ink-soft">{m.role}</span>
                </li>
              ))}
            </ul>
            {org.invite_code && (
              <div className="mt-6 rounded-xl border border-dashed border-stamp/50 p-4">
                <p className="text-sm text-ink-soft">Share this invite code with colleagues. They sign in, then join with it.</p>
                <p className="figures mt-2 select-all text-xl font-bold tracking-wide text-stamp">{org.invite_code}</p>
                <form action={rotateInvite} className="mt-3">
                  <input type="hidden" name="org_id" value={org.org_id} />
                  <button type="submit" className="text-sm text-ink-soft underline decoration-1 underline-offset-4 hover:text-ink">
                    Replace the code (the old one stops working)
                  </button>
                </form>
              </div>
            )}
            {org.role === "admin" && (
              <form action={inviteByEmail} className="mt-6">
                <input type="hidden" name="org_id" value={org.org_id} />
                <label htmlFor="invite_email" className="text-sm font-semibold text-ink-soft">
                  Or invite a colleague by email
                </label>
                <p className="text-sm text-ink-faint">They get the code and a link to join. Up to 20 invitations a day.</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <input id="invite_email" name="email" type="email" required maxLength={254} placeholder="colleague@company.com"
                    className="min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2" />
                  <button type="submit" className="rounded-lg bg-stamp px-4 py-2 font-semibold text-white hover:bg-stamp-deep">
                    Send invitation
                  </button>
                </div>
              </form>
            )}
          </section>
          <aside className="space-y-8">
            {me.organisations.length > 1 && (
              <form action={switchOrg} className="space-y-2">
                <label htmlFor="org_id" className="block text-sm font-semibold text-ink-soft">
                  Working in
                </label>
                <div className="flex gap-2">
                  <select id="org_id" name="org_id" defaultValue={org.org_id} className="min-w-0 flex-1 rounded-lg border border-rule bg-sheet px-3 py-2">
                    {me.organisations.map((o) => (
                      <option key={o.org_id} value={o.org_id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                  <button type="submit" className="rounded-lg border border-ink/20 px-4 py-2 font-medium hover:border-stamp">
                    Switch
                  </button>
                </div>
              </form>
            )}
            <form action={setTypes} className="space-y-2">
              <input type="hidden" name="org_id" value={org.org_id} />
              <fieldset disabled={org.role !== "admin"}>
                <legend className="text-sm font-semibold text-ink-soft">Your business</legend>
                <p className="mt-1 text-sm text-ink-faint">
                  Filters the tracker and the weekly digest. Leave all unticked to see everything.
                </p>
                <div className="mt-2 space-y-1.5">
                  {BUSINESS_TYPES.map((b) => (
                    <label key={b.value} className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        name="business_types"
                        value={b.value}
                        defaultChecked={org.business_types.includes(b.value)}
                        className="accent-[var(--stamp)]"
                      />
                      {b.label}
                    </label>
                  ))}
                </div>
              </fieldset>
              {org.role === "admin" ? (
                <button type="submit" className="rounded-lg border border-ink/20 px-4 py-2 font-medium hover:border-stamp">
                  Save
                </button>
              ) : (
                <p className="text-sm text-ink-faint">Admins can change this.</p>
              )}
            </form>
            <form action={setDigest} className="space-y-2">
              <p className="text-sm font-semibold text-ink-soft">Weekly digest</p>
              <label className="flex items-start gap-2">
                <input type="checkbox" name="enabled" defaultChecked={me.digest} className="mt-1 accent-[var(--stamp)]" />
                <span>
                  Email me the week&rsquo;s RBI changes for this business, every Monday.
                  <span className="block text-sm text-ink-faint">Sent to {me.email}</span>
                </span>
              </label>
              <button type="submit" className="rounded-lg border border-ink/20 px-4 py-2 font-medium hover:border-stamp">
                Save
              </button>
            </form>
            <form action={setSigninEmails} className="space-y-2">
              <p className="text-sm font-semibold text-ink-soft">Sign-in emails</p>
              <label className="flex items-start gap-2">
                <input type="checkbox" name="enabled" defaultChecked={me.signin_emails} className="mt-1 accent-[var(--stamp)]" />
                <span>
                  Tell me when my account signs in (at most once a day).
                </span>
              </label>
              <button type="submit" className="rounded-lg border border-ink/20 px-4 py-2 font-medium hover:border-stamp">
                Save
              </button>
            </form>
            <JoinForm compact code={code} />
            {me.is_admin && (
              <p>
                <a href="/admin" className="text-sm font-semibold text-stamp underline decoration-1 underline-offset-4">
                  RegLens health dashboard
                </a>
                <br />
                <a href="/admin/review" className="text-sm font-semibold text-stamp underline decoration-1 underline-offset-4">
                  Review queue
                </a>
              </p>
            )}
            <form
              action={async () => {
                "use server";
                await signOut({ redirectTo: "/" });
              }}
            >
              <button type="submit" className="text-sm text-ink-soft underline decoration-1 underline-offset-4 hover:text-ink">
                Sign out
              </button>
            </form>
          </aside>
        </div>
      ) : (
        <div className="mt-8 grid items-start gap-10 lg:grid-cols-2">
          <section className="rounded-2xl border border-ink/10 bg-sheet p-6 sm:p-8">
            <LensMascot mood="curious" className="h-16 w-16" />
            <h2 className="mt-3 text-xl font-bold">Create an organisation</h2>
            <p className="mt-2 text-ink-soft">
              Your team&rsquo;s questions stay private to its members. You become its admin.
            </p>
            <form action={createOrg} className="mt-5 space-y-4">
              <label className="block">
                <span className="text-sm font-semibold text-ink-soft">Organisation name</span>
                <input name="name" required minLength={2} maxLength={80} className="mt-1 w-full rounded-lg border border-rule bg-paper px-3 py-2" />
              </label>
              <fieldset>
                <legend className="text-sm font-semibold text-ink-soft">What does it do? (optional)</legend>
                <div className="mt-2 flex flex-wrap gap-2">
                  {BUSINESS_TYPES.map((b) => (
                    <label key={b.value} className="flex cursor-pointer items-center gap-2 rounded-full border border-rule px-3 py-1.5 text-sm has-[:checked]:border-stamp has-[:checked]:bg-stamp/10">
                      <input type="checkbox" name="business_types" value={b.value} className="accent-[var(--stamp)]" />
                      {b.label}
                    </label>
                  ))}
                </div>
              </fieldset>
              <button type="submit" className="rounded-xl bg-stamp px-5 py-3 font-semibold text-white hover:bg-stamp-deep">
                Create organisation
              </button>
            </form>
          </section>
          <JoinForm code={code} />
        </div>
      )}
    </>
  );
}

function JoinForm({ compact = false, code = "" }: { compact?: boolean; code?: string }) {
  return (
    <section className={compact ? "" : "rounded-2xl border border-ink/10 bg-sheet p-6 sm:p-8"}>
      <h2 className={compact ? "text-sm font-semibold text-ink-soft" : "text-xl font-bold"}>Join with an invite code</h2>
      <form action={joinOrg} className="mt-3 flex gap-2">
        <label htmlFor="invite_code" className="sr-only">
          Invite code
        </label>
        <input id="invite_code" name="invite_code" required minLength={6} defaultValue={code} className="figures min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2" />
        <button type="submit" className="rounded-lg border border-ink/20 px-4 py-2 font-medium hover:border-stamp">
          Join
        </button>
      </form>
    </section>
  );
}
