const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2016-02-25" -> "25 Feb 2016" (the way RBI circulars and Indian offices write dates). */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

export function todayIso(): string {
  const now = new Date();
  const tz = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - tz).toISOString().slice(0, 10);
}

/** "In force since 25 Feb 2016" / "In force 25 Feb 2016 to 20 Apr 2018". */
export function inForce(from: string, to: string | null): string {
  return to ? `In force ${formatDate(from)} to ${formatDate(to)}` : `In force since ${formatDate(from)}`;
}

/** The short name people use: "KYC Master Direction" rather than the full title. */
export function shortTitle(title: string): string {
  return title
    .replace(/\s*\(\s*Updated as on[^)]*\)\s*/i, "")
    .replace(/^Master Direction\s*[-–]\s*/i, "Master Direction: ")
    .trim();
}
