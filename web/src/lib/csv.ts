/** CSV for spreadsheets, safe to open: quoting per RFC 4180, and any cell that a spreadsheet
 *  would run as a formula (starting with = + - @, tab or CR) is prefixed with an apostrophe,
 *  so a note like "=HYPERLINK(...)" stays text (CSV formula injection, OWASP). */
const FORMULA = /^[=+\-@\t\r]/;

export function csvCell(value: unknown): string {
  let s = value === null || value === undefined ? "" : String(value);
  if (FORMULA.test(s)) s = `'${s}`;
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv(header: string[], rows: unknown[][]): string {
  // The byte-order mark makes Excel read UTF-8 (₹, curly quotes) correctly.
  return "﻿" + [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n") + "\r\n";
}
