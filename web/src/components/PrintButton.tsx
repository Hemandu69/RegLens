"use client";

export function PrintButton() {
  return (
    <button type="button" onClick={() => window.print()} className="no-print rounded-xl bg-stamp px-5 py-2.5 font-semibold text-white hover:bg-stamp-deep">
      Print or save as PDF
    </button>
  );
}
