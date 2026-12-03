"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, useTransition } from "react";

import {
  confirmDocument,
  decideAllMatching,
  decideAmendment,
  decideObligation,
  decideObligations,
} from "@/app/admin/review/actions";
import { formatDate } from "@/lib/format";
import { BUSINESS_TYPES, type ReviewAmendment, type ReviewDocument, type ReviewObligation } from "@/lib/types";
import { externalHref } from "@/lib/url";

const cleanNo = (n: string) => n.replace(/#\d+$/, "");

function TypePicker({ value, onChange, name }: { value: string[]; onChange: (v: string[]) => void; name: string }) {
  return (
    <fieldset className="flex flex-wrap gap-x-4 gap-y-1">
      <legend className="sr-only">{name}</legend>
      {BUSINESS_TYPES.map((b) => (
        <label key={b.value} className="flex items-center gap-1.5 text-sm">
          <input
            type="checkbox"
            checked={value.includes(b.value)}
            onChange={(e) => onChange(e.target.checked ? [...value, b.value] : value.filter((x) => x !== b.value))}
            className="accent-[var(--stamp)]"
          />
          {b.label}
        </label>
      ))}
    </fieldset>
  );
}

function Feedback({ text, error }: { text: string | null; error: boolean }) {
  if (!text) return null;
  return (
    <p role={error ? "alert" : "status"} className={`text-sm ${error ? "text-redtape" : "text-guilloche"}`}>
      {text}
    </p>
  );
}

/* ----------------------------------------------------------------------- obligations */

/** The shortcuts, shown above the queue. */
export function KeyboardHelp() {
  const keys: [string, string][] = [["j / k", "next / previous"], ["a", "approve"], ["x", "select"], ["r", "reason to reject"]];
  return (
    <p className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-faint">
      <span>Keyboard:</span>
      {keys.map(([k, what]) => (
        <span key={k}>
          <kbd className="rounded border border-ink/20 bg-sheet px-1.5 py-0.5 font-sans text-[0.7rem] text-ink">{k}</kbd> {what}
        </span>
      ))}
    </p>
  );
}

export function ObligationQueue({
  items,
  total,
  filter,
}: {
  items: ReviewObligation[];
  /** Everything waiting for this filter, on every page. */
  total: number;
  filter: { document_id: number | null; chapter: string | null };
}) {
  const router = useRouter();
  const [selected, setSelected] = useState<number[]>([]);
  // "Select all" covers every page: the server decides them, checking the count still matches.
  const [all, setAll] = useState(false);
  const [done, setDone] = useState<Record<number, string>>({});
  const [bulkNote, setBulkNote] = useState("");
  const [pending, start] = useTransition();
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const open = items.filter((i) => !done[i.id]);
  const listRef = useRef<HTMLOListElement>(null);
  const [focus, setFocus] = useState(0);

  // Keyboard review: j / k move between cards, a approves, x selects, r jumps to the reason.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey || t.closest("input, textarea, select, [contenteditable]")) return;
      const cards = [...(listRef.current?.querySelectorAll<HTMLElement>("[data-card]") ?? [])];
      if (!cards.length) return;
      const at = Math.min(focus, cards.length - 1);
      const go = (i: number) => {
        const next = Math.max(0, Math.min(cards.length - 1, i));
        setFocus(next);
        cards[next].focus();
        cards[next].scrollIntoView({ block: "nearest", behavior: "smooth" });
      };
      const card = cards[at];
      if (e.key === "j") go(at + 1);
      else if (e.key === "k") go(at - 1);
      else if (e.key === "a") card.querySelector<HTMLButtonElement>("[data-act=approve]")?.click();
      else if (e.key === "x") card.querySelector<HTMLInputElement>("[data-act=select]")?.click();
      else if (e.key === "r") card.querySelector<HTMLInputElement>("[data-act=reason]")?.focus();
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focus]);

  const waiting = total - Object.keys(done).length;
  const count = all ? waiting : selected.length;

  function bulk(decision: "approve" | "reject") {
    if (all) {
      const verb = decision === "approve" ? "Approve" : "Reject";
      if (!window.confirm(`${verb} all ${waiting} waiting obligations${waiting > open.length ? ", including the ones on other pages" : ""}? Each one ${decision === "approve" ? "goes to every team's tracker" : "is marked rejected"}.`)) return;
      start(async () => {
        const res = await decideAllMatching(filter, decision, waiting, bulkNote);
        if (res.ok) {
          setAll(false);
          setSelected([]);
          setMessage({ text: `${waiting} ${decision === "approve" ? "approved" : "rejected"}.`, error: false });
          router.refresh();
        } else setMessage({ text: res.message, error: true });
      });
      return;
    }
    const ids = selected.filter((id) => !done[id]);
    if (!ids.length) return;
    start(async () => {
      const res = await decideObligations(ids, decision, bulkNote);
      if (res.ok) {
        setDone((d) => ({ ...d, ...Object.fromEntries(ids.map((id) => [id, decision === "approve" ? "Approved" : "Rejected"])) }));
        setSelected([]);
        setMessage({ text: `${ids.length} ${decision === "approve" ? "approved" : "rejected"}.`, error: false });
      } else setMessage({ text: res.message, error: true });
    });
  }

  return (
    <div className="mt-5">
      <div className="sticky top-0 z-10 -mx-2 flex flex-wrap items-center gap-3 bg-paper/95 px-2 py-3 backdrop-blur-sm">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={all && waiting > 0}
            disabled={waiting === 0}
            onChange={(e) => {
              setAll(e.target.checked);
              setSelected(e.target.checked ? open.map((i) => i.id) : []);
            }}
            className="accent-[var(--stamp)]"
          />
          Select all{all && waiting > open.length ? ` ${waiting}, on every page` : ""}
        </label>
        <button type="button" disabled={pending || !count} onClick={() => bulk("approve")}
          className="rounded-lg bg-stamp px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-40">
          Approve {count || ""}
        </button>
        <input value={bulkNote} onChange={(e) => setBulkNote(e.target.value)} placeholder="Reason, for rejecting"
          aria-label="Reason for rejecting the selected obligations"
          className="min-w-[12rem] rounded-lg border border-rule bg-sheet px-3 py-1.5 text-sm" />
        <button type="button" disabled={pending || !count || !bulkNote.trim()} onClick={() => bulk("reject")}
          className="rounded-lg border border-redtape/50 px-3 py-1.5 text-sm font-semibold text-redtape disabled:opacity-40">
          Reject {count || ""}
        </button>
        {message && <Feedback text={message.text} error={message.error} />}
      </div>
      <ol ref={listRef} className="space-y-4">
        {items.map((o) => (
          <ObligationCard
            key={o.id}
            item={o}
            decided={done[o.id]}
            selected={selected.includes(o.id)}
            onSelect={(on) => {
              setAll(false); // unticking one card means "not all" any more
              setSelected((s) => (on ? [...s, o.id] : s.filter((x) => x !== o.id)));
            }}
            onDone={(label) => {
              setDone((d) => ({ ...d, [o.id]: label }));
              setSelected((s) => s.filter((x) => x !== o.id));
            }}
          />
        ))}
      </ol>
    </div>
  );
}

function ObligationCard({
  item,
  decided,
  selected,
  onSelect,
  onDone,
}: {
  item: ReviewObligation;
  decided?: string;
  selected: boolean;
  onSelect: (on: boolean) => void;
  onDone: (label: string) => void;
}) {
  const [actor, setActor] = useState(item.actor);
  const [action, setAction] = useState(item.action);
  const [deadline, setDeadline] = useState(item.deadline_text ?? "");
  const [types, setTypes] = useState<string[]>(item.applies_to);
  const [note, setNote] = useState("");
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);

  const changed =
    actor !== item.actor ||
    action !== item.action ||
    deadline !== (item.deadline_text ?? "") ||
    types.join() !== item.applies_to.join();

  function decide(decision: "approve" | "reject") {
    setError(null);
    start(async () => {
      const fields = changed ? { actor, action, deadline_text: deadline || null, applies_to: types } : undefined;
      const res = await decideObligation(item.id, decision, note, fields);
      if (res.ok) onDone(decision === "approve" ? (changed ? "Approved with your edits" : "Approved") : "Rejected");
      else setError(res.message);
    });
  }

  if (decided) {
    return (
      <li className="flex items-center gap-3 rounded-2xl border border-ink/10 bg-sheet/60 px-5 py-3 text-sm text-ink-soft">
        <span className={`stamp px-2 py-0.5 text-xs font-extrabold ${decided === "Rejected" ? "!text-redtape" : ""}`}>{decided}</span>
        <span className="figures font-bold">¶ {cleanNo(item.para_no)}</span>
        <span className="truncate">{action}</span>
      </li>
    );
  }

  return (
    <li data-card tabIndex={-1} className="grid gap-5 rounded-2xl border border-ink/10 bg-sheet p-5 outline-none focus:border-stamp focus:ring-2 focus:ring-stamp/30 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="min-w-0">
        <div className="flex items-center gap-3">
          <input type="checkbox" data-act="select" checked={selected} onChange={(e) => onSelect(e.target.checked)}
            aria-label={`Select obligation from paragraph ${cleanNo(item.para_no)}`} className="accent-[var(--stamp)]" />
          <Link href={`/documents/${item.document_id}?para=${item.paragraph_id}`} target="_blank"
            className="figures font-sans text-sm font-bold text-stamp underline decoration-1 underline-offset-4">
            ¶ {cleanNo(item.para_no)}
          </Link>
          <span className="truncate text-xs text-ink-faint">{item.chapter ?? item.document_title}</span>
        </div>
        <p className="reading mt-3 max-h-56 overflow-auto whitespace-pre-line text-[0.95rem] leading-relaxed text-ink">
          {item.paragraph_text}
        </p>
      </div>
      <div className="space-y-3">
        <p className="text-xs text-ink-faint">
          Extracted by {item.extracted_by === "llm" ? "the LLM (quoted, numbers checked)" : "rules"}. Correct anything, then approve.
        </p>
        <label className="block text-sm text-ink-soft">
          Who must act
          <input value={actor} onChange={(e) => setActor(e.target.value)}
            className="mt-1 block w-full rounded-lg border border-rule bg-paper px-3 py-1.5 text-ink" />
        </label>
        <label className="block text-sm text-ink-soft">
          What they must do
          <textarea value={action} onChange={(e) => setAction(e.target.value)} rows={3}
            className="mt-1 block w-full resize-y rounded-lg border border-rule bg-paper px-3 py-1.5 text-ink" />
        </label>
        <label className="block text-sm text-ink-soft">
          By when (if stated)
          <input value={deadline} onChange={(e) => setDeadline(e.target.value)} placeholder="e.g. within 30 days"
            className="mt-1 block w-full rounded-lg border border-rule bg-paper px-3 py-1.5 text-ink" />
        </label>
        <div className="text-sm text-ink-soft">
          Applies to (none ticked = every regulated entity)
          <div className="mt-1"><TypePicker name="Applies to" value={types} onChange={setTypes} /></div>
        </div>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <button type="button" data-act="approve" disabled={pending} onClick={() => decide("approve")}
            className="rounded-lg bg-stamp px-4 py-2 text-sm font-semibold text-white hover:bg-stamp-deep disabled:opacity-40">
            {changed ? "Save and approve" : "Approve"}
          </button>
          <input data-act="reason" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason, for rejecting"
            aria-label="Reason for rejecting" className="min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2 text-sm" />
          <button type="button" disabled={pending || !note.trim()} onClick={() => decide("reject")}
            className="rounded-lg border border-redtape/50 px-4 py-2 text-sm font-semibold text-redtape disabled:opacity-40">
            Reject
          </button>
        </div>
        <Feedback text={error} error />
      </div>
    </li>
  );
}

/* ----------------------------------------------------------------------- amendments */

export function AmendmentQueue({ items }: { items: ReviewAmendment[] }) {
  if (!items.length) return <p className="py-12 text-ink-soft">No amendment links waiting for review.</p>;
  return (
    <ol className="mt-6 space-y-4">
      {items.map((a) => (
        <AmendmentCard key={a.id} item={a} />
      ))}
    </ol>
  );
}

function AmendmentCard({ item }: { item: ReviewAmendment }) {
  const [newText, setNewText] = useState(item.new_text ?? "");
  const [note, setNote] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const needsText = ["amend", "substitute", "insert"].includes(item.action) && item.origin !== "footnote";

  function decide(decision: "approve" | "reject") {
    setError(null);
    start(async () => {
      const res = await decideAmendment(item.id, decision, note, newText !== (item.new_text ?? "") ? newText : undefined);
      if (res.ok) setResult(decision === "approve" ? `Approved${res.message ? `: ${res.message}` : ""}` : "Rejected");
      else setError(res.message);
    });
  }

  if (result) {
    return (
      <li className="flex items-center gap-3 rounded-2xl border border-ink/10 bg-sheet/60 px-5 py-3 text-sm text-ink-soft">
        <span className={`stamp px-2 py-0.5 text-xs font-extrabold ${result === "Rejected" ? "!text-redtape" : ""}`}>{result.split(":")[0]}</span>
        <span>¶ {item.target_para_no} of {item.target_document_title}</span>
      </li>
    );
  }

  return (
    <li className="rounded-2xl border border-ink/10 bg-sheet p-5">
      <p className="text-sm text-ink-soft">
        <span className="font-semibold capitalize text-ink">{item.action}</span> ¶ {item.target_para_no ?? "?"} of{" "}
        {item.target_document_title ?? "an unresolved document"}, in force from{" "}
        {item.effective_from ? formatDate(item.effective_from) : "a date not stated"}
        <span className="block text-ink-faint">
          Found in {item.origin === "footnote" ? "the direction's own footnote" : "the amending circular's text"}
          {item.source ? `: ${item.source}` : ""}
        </span>
      </p>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div>
          <p className="text-xs font-semibold text-ink-faint">Wording RegLens holds now</p>
          <p className="reading mt-1 max-h-48 overflow-auto rounded-lg border border-rule bg-paper p-3 text-sm">
            {item.current_text ?? "No current paragraph found for this number."}
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold text-ink-faint">
            {item.origin === "footnote" ? "Earlier wording (from the footnote)" : "New wording from this amendment"}
          </p>
          {item.origin === "footnote" ? (
            <p className="reading mt-1 max-h-48 overflow-auto rounded-lg border border-rule bg-paper p-3 text-sm">
              {item.old_text ?? "Not stated: approving links it without rebuilding an earlier version."}
            </p>
          ) : (
            <textarea value={newText} onChange={(e) => setNewText(e.target.value)} rows={6}
              aria-label="New wording" placeholder={needsText ? "Paste the new wording from the circular" : ""}
              className="reading mt-1 block w-full resize-y rounded-lg border border-rule bg-paper p-3 text-sm" />
          )}
        </div>
      </div>
      {item.evidence && <p className="mt-3 text-xs text-ink-faint">Evidence: &ldquo;{item.evidence.slice(0, 300)}&rdquo;</p>}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button type="button" disabled={pending || (needsText && !newText.trim())} onClick={() => decide("approve")}
          className="rounded-lg bg-stamp px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
          Approve
        </button>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason, for rejecting"
          aria-label="Reason for rejecting" className="min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2 text-sm" />
        <button type="button" disabled={pending || !note.trim()} onClick={() => decide("reject")}
          className="rounded-lg border border-redtape/50 px-4 py-2 text-sm font-semibold text-redtape disabled:opacity-40">
          Reject
        </button>
        {item.source_url && (
          <a href={externalHref(item.source_url)} target="_blank" rel="noopener" className="text-sm text-guilloche underline decoration-1 underline-offset-4">
            Open the circular
          </a>
        )}
      </div>
      <Feedback text={error} error />
    </li>
  );
}

/* ----------------------------------------------------------------------- documents */

export function DocumentQueue({ items }: { items: ReviewDocument[] }) {
  return (
    <>
    <p className="mt-6 max-w-[42rem] text-sm text-ink-soft">
      Tick the businesses each document binds, as its own applicability section says, then confirm.
      Confirming with nothing ticked means it binds every regulated entity. This decides which
      tracker and digest each document reaches.
    </p>
    <ol className="mt-4 divide-y divide-rule rounded-2xl border border-ink/10 bg-sheet">
      {items.map((d) => (
        <DocumentRow key={d.id} item={d} />
      ))}
    </ol>
    </>
  );
}

function DocumentRow({ item }: { item: ReviewDocument }) {
  const [types, setTypes] = useState<string[]>(item.applies_to);
  const [confirmed, setConfirmed] = useState(item.applies_to_confirmed);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  return (
    <li className="grid gap-3 px-5 py-4 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-center">
      <div className="min-w-0">
        <a href={externalHref(item.url)} target="_blank" rel="noopener" className="font-semibold text-ink underline decoration-ink/20 underline-offset-4">
          {item.title.replace(/\s*\(\s*Updated.*$/i, "")}
        </a>
        <p className="figures mt-0.5 text-xs text-ink-faint">
          {item.ref_no ?? item.doc_type}, issued {item.issued_on ? formatDate(item.issued_on) : "date not stated"}
        </p>
        <div className="mt-2"><TypePicker name={`Businesses bound by ${item.title}`} value={types} onChange={(v) => { setTypes(v); setConfirmed(false); }} /></div>
        <Feedback text={error} error />
      </div>
      {confirmed ? (
        <span className="stamp justify-self-start px-2 py-0.5 text-xs font-extrabold">Confirmed</span>
      ) : (
        <button type="button" disabled={pending}
          onClick={() => start(async () => {
            const res = await confirmDocument(item.id, types);
            if (res.ok) setConfirmed(true);
            else setError(res.message);
          })}
          className="justify-self-start rounded-lg bg-stamp px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
          Confirm
        </button>
      )}
    </li>
  );
}
