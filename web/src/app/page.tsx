import { Suspense } from "react";

import { AskPanel } from "@/components/AskPanel";
import { Rosette } from "@/components/Guilloche";
import { ContactCard } from "@/components/ContactCard";
import { DigestSignup } from "@/components/DigestSignup";
import { ForYou } from "@/components/ForYou";
import { HowItWorks, LiveRegister } from "@/components/HomeStory";

export default function Home() {
  return (
    <div className="relative overflow-x-clip">
      {/* The engraved rosette: the page's one memorable thing. Draws itself once. */}
      <div
        className="pointer-events-none absolute -right-80 -top-28 hidden w-[46rem] md:block lg:-right-52 xl:-right-28"
        aria-hidden="true"
      >
        <div className="scroll-turn">
          <Rosette engrave />
        </div>
      </div>
      <div className="pointer-events-none absolute -right-40 -top-6 w-[22rem] opacity-35 md:hidden" aria-hidden="true">
        <Rosette />
      </div>

      <section className="relative mx-auto max-w-6xl px-5 pt-10 sm:px-8 sm:pt-16">
        <h1 className="max-w-[13ch] text-[clamp(2.6rem,6.4vw,5.2rem)] font-extrabold leading-[0.98] tracking-[-0.035em] text-ink">
          Ask what the RBI directions actually say.
        </h1>
        <p className="mt-6 max-w-[34rem] text-lg leading-relaxed text-ink-soft">
          Every line of the answer points to the paragraph it came from, and to the dates that
          paragraph was in force. When the directions don&rsquo;t cover your question, RegLens
          tells you so instead of guessing.
        </p>
      </section>

      <AskPanel />
      {/* Signed in: what changed for this team. Visitors see nothing here. */}
      <Suspense fallback={null}>
        <ForYou />
      </Suspense>
      <HowItWorks />
      <Suspense fallback={null}>
        <LiveRegister />
      </Suspense>
      <section className="mx-auto mt-24 max-w-6xl px-5 sm:px-8">
        <div className="rounded-2xl border border-dashed border-ink/25 p-7 sm:p-9">
          <DigestSignup />
        </div>
      </section>
      <ContactCard />
    </div>
  );
}
