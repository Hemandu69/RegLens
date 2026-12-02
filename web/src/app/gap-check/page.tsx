import type { Metadata } from "next";

import { GapCheck } from "@/components/GapCheck";

export const metadata: Metadata = {
  title: "Policy gap check",
  description:
    "Paste your KYC, lending, outsourcing or fraud policy and see which RBI requirements it seems to cover, partly cover or miss, each cited to its paragraph.",
};

export default function GapCheckPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <h1 className="max-w-3xl text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        Check a policy against the RBI rules
      </h1>
      <p className="mt-4 max-w-[42rem] text-lg leading-relaxed text-ink-soft">
        Paste your policy. RegLens lists every requirement in the directions for your topic and
        business, and marks each as covered, partly covered or missing, with the passage of your
        policy that comes closest.
      </p>
      <p className="mt-3 max-w-[42rem] text-sm text-ink-faint">
        Your policy is compared in memory and dropped: it is never stored, logged or sent to an AI
        model. This compares meaning, so a policy can mention a requirement without meeting it. A
        first pass for your compliance team, not an audit and not legal advice.
      </p>
      <GapCheck />
    </div>
  );
}
