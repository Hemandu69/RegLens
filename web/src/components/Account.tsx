import Link from "next/link";

import { getSession, signOut } from "@/auth";

/** Header account area. Reads the session, so it renders behind <Suspense>. */
export async function Account() {
  const session = await getSession();
  if (!session?.uid) {
    return (
      <Link
        href="/signin"
        className="ml-1 whitespace-nowrap rounded-full border border-ink/20 px-3.5 py-2 font-medium text-ink hover:border-stamp hover:text-stamp"
      >
        Sign in
      </Link>
    );
  }
  const name = session.user?.name ?? session.user?.email ?? "Account";
  const initials = name
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
  return (
    <>
      <Link href="/tracker" className="rounded px-2 py-2 text-ink-soft hover:text-ink sm:px-3">
        Tracker
      </Link>
      <Link href="/history" className="hidden rounded px-3 py-2 text-ink-soft hover:text-ink lg:inline">
        History
      </Link>
      <Link
        href="/org"
        className="ml-1 flex shrink-0 items-center gap-2 rounded-full border border-ink/15 py-1 pl-1 pr-3 hover:border-stamp"
        title={name}
      >
        <span className="figures grid h-7 w-7 place-items-center rounded-full bg-stamp text-xs font-bold text-white">
          {initials}
        </span>
        <span className="hidden text-ink lg:inline">Organisation</span>
      </Link>
      <form
        action={async () => {
          "use server";
          await signOut({ redirectTo: "/" });
        }}
      >
        <button type="submit" className="hidden rounded px-3 py-2 text-ink-soft hover:text-ink lg:inline">
          Sign out
        </button>
      </form>
    </>
  );
}
