import type { Metadata } from "next";
import { Literata, Schibsted_Grotesk } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";

import { Account } from "@/components/Account";
import { ChatWidget } from "@/components/ChatWidget";
import { WaveBand } from "@/components/Guilloche";
import { LensMark } from "@/components/Illustrations";
import { SITE_URL } from "@/lib/site";

import "./globals.css";

const schibsted = Schibsted_Grotesk({
  subsets: ["latin"],
  variable: "--font-schibsted",
  display: "swap",
});

const literata = Literata({
  subsets: ["latin"],
  variable: "--font-literata",
  display: "swap",
  style: ["normal", "italic"],
});

const DESCRIPTION =
  "Ask questions about RBI directions and get answers that cite the exact paragraph, dated. A research assistant, not legal advice.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: "RegLens: what the RBI directions actually say", template: "%s · RegLens" },
  description: DESCRIPTION,
  applicationName: "RegLens",
  keywords: ["RBI", "KYC", "digital lending", "payment aggregator", "PPI", "RBI master direction", "compliance", "India"],
  openGraph: { type: "website", siteName: "RegLens", locale: "en_IN", title: "RegLens", description: DESCRIPTION },
  twitter: { card: "summary_large_image" },
  alternates: { types: { "application/rss+xml": [{ url: "/feed.xml", title: "RegLens: RBI directions" }] } },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en-IN" className={`${schibsted.variable} ${literata.variable} antialiased`}>
      <body className="flex min-h-screen flex-col">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-sheet focus:px-4 focus:py-2"
        >
          Skip to content
        </a>
        <header className="relative z-10">
          <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-5 sm:gap-6 sm:px-8">
            <Link href="/" className="group flex items-center gap-2.5 text-ink" aria-label="RegLens home">
              <LensMark className="h-8 w-8 transition-transform duration-300 group-hover:-rotate-12" />
              <span className="text-[1.35rem] font-extrabold tracking-[-0.02em]">RegLens</span>
            </Link>
            <nav aria-label="Main" className="ml-auto flex items-center gap-0 whitespace-nowrap text-[0.95rem] sm:gap-2">
              <Link href="/" className="rounded px-2 py-2 text-ink-soft hover:text-ink sm:px-3">
                Ask
              </Link>
              <Link href="/digest" className="hidden rounded px-3 py-2 text-ink-soft hover:text-ink md:inline">
                This week
              </Link>
              <Link href="/coverage" className="rounded px-2 py-2 text-ink-soft hover:text-ink sm:px-3">
                Coverage
              </Link>
              <Suspense fallback={<span className="inline-block h-9 w-[5.25rem]" aria-hidden="true" />}>
                <Account />
              </Suspense>
            </nav>
          </div>
        </header>

        <main id="main" className="relative flex-1">
          {children}
        </main>

        <footer className="relative mt-24 text-sm text-ink-soft">
          <WaveBand className="h-12 w-full" />
          <div className="mx-auto grid max-w-6xl gap-6 px-5 py-10 sm:grid-cols-[1.4fr_1fr] sm:px-8">
            <p className="max-w-prose leading-relaxed">
              RegLens is a research assistant, not legal advice. It reads RBI directions and
              circulars published at rbi.org.in and always links back to them. Check the
              official text before acting on anything.
            </p>
            <p className="leading-relaxed sm:text-right">
              Not affiliated with or endorsed by the Reserve Bank of India.
              <br />
              <Link href="/coverage" className="text-guilloche underline decoration-1 underline-offset-4">
                See what RegLens covers
              </Link>
              <br />
              <Link href="/digest" className="text-guilloche underline decoration-1 underline-offset-4">
                This week&rsquo;s changes
              </Link>
              <br />
              <Link href="/gap-check" className="text-guilloche underline decoration-1 underline-offset-4">
                Check a policy against the rules
              </Link>
              <br />
              <Link href="/recruiter" className="text-guilloche underline decoration-1 underline-offset-4">
                How RegLens is built
              </Link>
            </p>
          </div>
        </footer>
        <ChatWidget />
      </body>
    </html>
  );
}
