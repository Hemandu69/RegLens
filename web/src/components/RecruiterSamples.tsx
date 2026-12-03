import { ForYouPanel, type Overview } from "@/components/ForYou";
import { ProgressPanel } from "@/components/ReviewProgress";
import type { ReviewProgress } from "@/lib/types";

/*
  The signed-in features of RegLens, shown on /recruiter with sample data so anyone can see
  them without an account. The team home panel and review progress are the real components;
  the rest mirror what the app renders. Every block is labelled as sample data.
*/

function Sample({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <figure className="min-w-0">
      <figcaption className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-lg font-bold">{title}</span>
        <span className="rounded-full border border-ink/20 px-2 py-0.5 text-[0.7rem] font-semibold text-ink-soft">Sample data</span>
      </figcaption>
      <p className="mt-1 max-w-2xl text-sm text-ink-soft">{note}</p>
      <div className="mt-3">{children}</div>
    </figure>
  );
}

const OVERVIEW: Overview = {
  org: { name: "Acme Lending", business_types: ["digital_lender"] },
  today: "2026-12-02",
  week: {
    start: "2026-11-30",
    summary: "1 amended paragraph and 3 new obligations.",
    documents: [],
    obligations: 3,
    empty: false,
    changes: [{ document_id: 30, document_title: "NBFC Credit Facilities Directions, 2025", para_no: "11(1)", action: "substitute", paragraph_id: 0 }],
  },
  followed_changes: [{ document_id: 29, document_title: "NBFC KYC Directions", para_no: "42(1)", paragraph_id: 0, action: "substitute", effective_from: "2026-11-27" }],
  following: true,
  due: [
    { obligation_id: 1, document_id: 29, para_no: "41(1)", actor: "The NBFC", action: "shall review risk categorisation of accounts at least once in every six months", due_date: "2026-11-28", overdue: true, mine: false, recurrence: "every 6 months" },
    { obligation_id: 2, document_id: 30, para_no: "12(1)", actor: "The NBFC", action: "shall designate nodal grievance redressal officers", due_date: "2026-12-10", overdue: false, mine: true, recurrence: null },
  ],
  due_total: 2,
  counts: { todo: 140, in_progress: 22, done: 61, not_applicable: 9, changed: 3 },
  total: 232,
};

const PROGRESS: ReviewProgress[] = [
  {
    document_id: 30,
    title: "Reserve Bank of India (Non-Banking Financial Companies – Credit Facilities) Directions, 2025",
    approved: 120, rejected: 18, pending: 223, total: 361,
    chapters: [
      { chapter: "Chapter III: Digital Lending", pending: 64 },
      { chapter: "Chapter VI: Project Finance", pending: 40 },
    ],
  },
  { document_id: 26, title: "Master Direction on Regulation of Payment Aggregator (PA)", approved: 80, rejected: 4, pending: 8, total: 92, chapters: [] },
];

const ICS = `BEGIN:VEVENT
DTSTART;VALUE=DATE:20270115
SUMMARY:¶41(1): The NBFC shall review risk categorisation
  at least once in every six months
RRULE:FREQ=MONTHLY;INTERVAL=6
URL:https://…/documents/29?para=…
END:VEVENT`;

export function RecruiterSamples() {
  return (
    <div className="mt-8 space-y-14">
      <Sample
        title="The team's home: what changed for them"
        note="Signed-in members see this under the ask box: this week's reviewed changes for their business, approved changes to paragraphs they follow, what's due (overdue first, theirs marked) and the tracker at a glance."
      >
        <div className="-mx-5 sm:-mx-8">
          <ForYouPanel o={OVERVIEW} />
        </div>
      </Sample>

      <div className="grid gap-12 lg:grid-cols-2">
        <Sample
          title="A tracker row"
          note="Every approved obligation, cited to its paragraph, with a status, an owner, encrypted notes and a due date. Recurring duties repeat in the calendar."
        >
          <div className="rounded-2xl border border-ink/10 bg-sheet p-5">
            <p className="figures text-sm font-bold text-stamp">¶ 41(1) <span className="font-normal text-ink-faint">NBFC KYC Directions, 2025</span></p>
            <p className="reading mt-2 text-ink">
              <strong>The NBFC</strong> shall put in place a system of periodic review of risk categorisation of accounts, at least once in every six months.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
              <span className="rounded-lg border-2 border-stamp/50 px-2.5 py-1 font-semibold text-stamp">In progress</span>
              <span className="rounded-lg border border-rule px-2.5 py-1 text-ink">Owner: Priya</span>
              <span className="figures rounded-lg border border-rule px-2.5 py-1 text-ink">Due 15 Jan 2027</span>
              <span className="rounded-full border border-guilloche/40 px-2.5 py-0.5 text-xs text-guilloche">Repeats every 6 months</span>
            </div>
            <p className="mt-3 rounded-lg bg-paper px-3 py-2 text-sm text-ink-soft">Note: risk model v3 goes live in January; review after that.</p>
          </div>
        </Sample>

        <Sample
          title="The review queue"
          note="Nothing RegLens extracts is trusted until it's decided here: a rule check settles plain duties and non-duties with a recorded reason, and borderline ones wait for a person. Progress per direction, a chapter at a time, with keyboard shortcuts; a whole-chapter decision must repeat the count the reviewer saw."
        >
          <div className="rounded-2xl border border-ink/10 bg-paper/60 p-4">
            <ProgressPanel docs={PROGRESS} doc="30" chapter="Chapter III: Digital Lending" />
          </div>
        </Sample>

        <Sample
          title="A change alert"
          note="Follow a paragraph and get one email when a reviewed change to it is approved: old wording struck through, new wording highlighted."
        >
          <div className="rounded-2xl border border-ink/10 bg-sheet p-5 text-sm">
            <p className="font-sans text-xs font-bold text-stamp">RegLens Post <span className="font-normal text-ink-faint">/ Change alert</span></p>
            <p className="mt-2 text-lg font-extrabold">A paragraph you follow changed</p>
            <p className="mt-2 font-semibold">NBFC KYC Directions, <span className="text-stamp">¶ 42(1)</span></p>
            <p className="reading mt-2 border-l-[3px] border-redtape bg-redtape/5 px-3 py-2 text-ink-soft line-through">…at least once in every two years for high-risk customers…</p>
            <p className="reading mt-1.5 border-l-[3px] border-guilloche bg-guilloche/5 px-3 py-2 text-ink">…at least once every year for high-risk customers…</p>
          </div>
        </Sample>

        <Sample
          title="The team calendar"
          note="Due dates as a private iCalendar feed for Google, Outlook or Apple Calendar, with the repeat rule read from the paragraph's own words. Signed link; notes never included."
        >
          <pre className="figures overflow-x-auto rounded-2xl border border-ink/10 bg-ink p-5 text-[0.8rem] leading-relaxed text-paper">{ICS}</pre>
        </Sample>
      </div>
    </div>
  );
}
