import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Seal } from "@/components/Guilloche";
import { TiedFile } from "@/components/Illustrations";
import { api } from "@/lib/api";
import { formatDate, shortTitle, todayIso } from "@/lib/format";
import type { DocumentSummary } from "@/lib/types";

export const metadata: Metadata = { title: "Coverage" };

const TOPIC: Record<string, string> = {
  kyc: "KYC",
  digital_lending: "Digital lending",
  payment_aggregators: "Payment aggregators",
  ppi: "Prepaid instruments",
  conduct: "Fair conduct",
  outsourcing: "Outsourcing",
  fraud: "Fraud risk",
};

export default function CoveragePage() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        What RegLens has read
      </h1>
      <p className="mt-4 max-w-[38rem] text-lg leading-relaxed text-ink-soft">
        RegLens only answers from the documents below. Anything outside them gets &ldquo;not
        covered&rdquo;, never a guess. It covers KYC, digital lending, payment aggregators,
        prepaid payment instruments, fair conduct and Key Fact Statements, outsourcing, and fraud
        risk management.
      </p>
      <Suspense
        fallback={
          <div className="mt-10 flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Loading the register…
          </div>
        }
      >
        <Register />
      </Suspense>
    </div>
  );
}

async function Register() {
  const docs = await api<DocumentSummary[]>("/documents");
  if (docs.length === 0) {
    return (
      <div className="mt-12 flex items-center gap-8">
        <TiedFile className="h-36 w-56" />
        <p className="max-w-sm text-ink-soft">
          Nothing is indexed yet. Import and parse a document, then embed it, and it appears here.
        </p>
      </div>
    );
  }
  const today = todayIso();
  const current = docs.filter((d) => !d.withdrawn_on || d.withdrawn_on > today);
  const repealed = docs.filter((d) => d.withdrawn_on && d.withdrawn_on <= today);
  return (
    <>
      <DocTable docs={current} caption="Documents RegLens answers from" />
      {repealed.length > 0 && (
        <details className="group mt-10">
          <summary className="cursor-pointer list-none text-ink">
            <span className="text-xl font-extrabold tracking-[-0.02em]">Repealed by RBI</span>
            <span className="ml-3 text-sm text-ink-soft underline decoration-1 underline-offset-4 group-open:hidden">
              Show {repealed.length}
            </span>
          </summary>
          <p className="mt-2 max-w-[40rem] text-ink-soft">
            RegLens keeps these for questions about dates before they were repealed. For any later
            date they are never used.
          </p>
          <DocTable docs={repealed} caption="Repealed documents, kept for earlier dates" repealed />
        </details>
      )}
    </>
  );
}

function DocTable({ docs, caption, repealed = false }: { docs: DocumentSummary[]; caption: string; repealed?: boolean }) {
  return (
    <div className={`mt-6 overflow-x-auto rounded-2xl border border-ink/10 bg-sheet ${repealed ? "opacity-80" : "mt-10"}`}>
      <table className="w-full min-w-[44rem] border-collapse text-left">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-rule text-sm text-ink-soft">
            <th scope="col" className="px-5 py-3 font-semibold">Document</th>
            <th scope="col" className="px-3 py-3 font-semibold">{repealed ? "In force" : "Issued"}</th>
            <th scope="col" className="px-3 py-3 font-semibold">Topics</th>
            <th scope="col" className="px-3 py-3 text-right font-semibold">Paragraphs</th>
            <th scope="col" className="px-5 py-3 text-right font-semibold">Changes tracked</th>
          </tr>
        </thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id} className="border-b border-rule last:border-0">
              <td className="px-5 py-4">
                <Link href={`/documents/${d.id}`} className="font-semibold text-ink underline decoration-rule decoration-1 underline-offset-4 hover:decoration-stamp">
                  {shortTitle(d.title)}
                </Link>
                <p className="figures mt-0.5 text-sm text-ink-faint">{d.ref_no}</p>
                {!repealed && !d.applies_to_confirmed && (
                  <p className="mt-1 text-[0.8rem] text-ink-soft">Which business types it applies to isn&rsquo;t confirmed yet.</p>
                )}
              </td>
              <td className="figures px-3 py-4 text-sm">
                {repealed ? (
                  <>
                    {formatDate(d.issued_on)} to
                    <span className="block text-redtape">{formatDate(d.withdrawn_on ?? null)}</span>
                  </>
                ) : (
                  formatDate(d.issued_on)
                )}
              </td>
              <td className="px-3 py-4 text-sm">{d.topics.map((t) => TOPIC[t] ?? t).join(", ") || "Not classified"}</td>
              <td className="figures px-3 py-4 text-right">{d.paragraphs}</td>
              <td className="figures px-5 py-4 text-right">
                {d.amendments_approved}
                {!repealed && d.amendments_pending > 0 && (
                  <span className="block text-[0.8rem] text-ink-faint">{d.amendments_pending} awaiting review</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
