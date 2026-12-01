"use client";

import Link from "next/link";
import { useMemo, useState, useTransition } from "react";

import { saveObligation } from "@/app/tracker/actions";
import { BUSINESS_TYPES, TRACKER_STATUSES, type Org, type TrackerItem, type TrackerPatch, type TrackerStatus } from "@/lib/types";

type Member = Org["members"][number];
type View = TrackerStatus | "open";

const STATUS_STYLE: Record<TrackerStatus, string> = {
  todo: "border-ink/25 text-ink",
  in_progress: "border-guilloche text-guilloche",
  done: "border-stamp text-stamp",
  not_applicable: "border-ink/15 text-ink-faint",
};

const typeLabel = (t: string) => BUSINESS_TYPES.find((b) => b.value === t)?.label ?? t;

export function TrackerBoard({ initial, members }: { initial: TrackerItem[]; members: Member[] }) {
  const [items, setItems] = useState(initial);
  const [view, setView] = useState<View>("open");
  const [query, setQuery] = useState("");
  const [owner, setOwner] = useState("");
  const [changedOnly, setChangedOnly] = useState(false);

  const counts = useMemo(() => {
    const c: Record<TrackerStatus, number> = { todo: 0, in_progress: 0, done: 0, not_applicable: 0 };
    for (const i of items) c[i.status] += 1;
    return c;
  }, [items]);
  const changedCount = items.filter((i) => i.paragraph_changed).length;

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter(
      (i) =>
        (view === "open" ? i.status === "todo" || i.status === "in_progress" : i.status === view) &&
        (!owner || (owner === "none" ? !i.owner_user_id : i.owner_user_id === owner)) &&
        (!changedOnly || i.paragraph_changed) &&
        (!q || `${i.action} ${i.actor} ${i.para_no} ${i.notes ?? ""}`.toLowerCase().includes(q)),
    );
  }, [items, view, query, owner, changedOnly]);

  // Grouped by document, then chapter, in the order the API returns (reading order).
  const groups = useMemo(() => {
    const out: { key: string; doc: string; ref: string | null; chapter: string | null; rows: TrackerItem[] }[] = [];
    for (const i of shown) {
      const key = `${i.document_id}|${i.chapter ?? ""}`;
      const last = out[out.length - 1];
      if (last?.key === key) last.rows.push(i);
      else out.push({ key, doc: i.document_title, ref: i.ref_no, chapter: i.chapter, rows: [i] });
    }
    return out;
  }, [shown]);

  const replace = (item: TrackerItem) =>
    setItems((all) => all.map((i) => (i.obligation_id === item.obligation_id ? item : i)));

  const tallies: { value: View; label: string; n: number }[] = [
    { value: "open", label: "Open", n: counts.todo + counts.in_progress },
    ...TRACKER_STATUSES.map((s) => ({ value: s.value, label: s.label, n: counts[s.value] })),
  ];

  return (
    <section className="mt-8" aria-label="Obligations">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Show">
        {tallies.map((t) => (
          <button
            key={t.value}
            type="button"
            aria-pressed={view === t.value}
            onClick={() => setView(t.value)}
            className={`flex items-baseline gap-2 rounded-xl border px-4 py-2 text-left transition-colors ${
              view === t.value
                ? "border-stamp bg-stamp text-white"
                : "border-ink/15 bg-sheet text-ink hover:border-stamp"
            }`}
          >
            <span className="figures text-xl font-extrabold">{t.n}</span>
            <span className="text-sm">{t.label}</span>
          </button>
        ))}
      </div>

      <div className="mt-4 flex flex-wrap items-end gap-3 border-b border-rule pb-5">
        <label className="flex min-w-[14rem] flex-1 flex-col gap-1 text-sm text-ink-soft">
          Search
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="records, V-CIP, 46(b)…"
            className="rounded-lg border border-rule bg-paper px-3 py-2 text-[0.95rem] text-ink placeholder:text-ink-faint"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-ink-soft">
          Owner
          <select
            value={owner}
            onChange={(e) => setOwner(e.target.value)}
            className="rounded-lg border border-rule bg-paper px-3 py-2 text-[0.95rem] text-ink"
          >
            <option value="">Anyone</option>
            <option value="none">Nobody yet</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name ?? m.email}
              </option>
            ))}
          </select>
        </label>
        {changedCount > 0 && (
          <label className="flex items-center gap-2 pb-2 text-sm text-ink">
            <input type="checkbox" checked={changedOnly} onChange={(e) => setChangedOnly(e.target.checked)} className="accent-[var(--redtape)]" />
            Paragraph amended since ({changedCount})
          </label>
        )}
      </div>

      <p className="sr-only" aria-live="polite">
        {shown.length} obligations shown
      </p>
      {groups.length === 0 ? (
        <p className="py-12 text-ink-soft">Nothing here with these filters.</p>
      ) : (
        groups.map((g) => (
          <div key={g.key} className="mt-8">
            <h2 className="sticky top-0 z-10 -mx-2 bg-paper/95 px-2 py-2 backdrop-blur-sm">
              <span className="font-sans text-sm font-bold text-guilloche">{g.chapter ?? "General"}</span>
              <span className="ml-2 text-sm text-ink-faint">{g.ref ?? g.doc}</span>
            </h2>
            <ol className="divide-y divide-rule rounded-2xl border border-ink/10 bg-sheet">
              {g.rows.map((i) => (
                <Row key={i.obligation_id} item={i} members={members} onSaved={replace} />
              ))}
            </ol>
          </div>
        ))
      )}
      <p className="mt-10 max-w-[40rem] text-sm text-ink-faint">
        RegLens is a research assistant, not legal advice. Each line is a summary; the paragraph
        it links to is the rule.
      </p>
    </section>
  );
}

function Row({
  item,
  members,
  onSaved,
}: {
  item: TrackerItem;
  members: Member[];
  onSaved: (i: TrackerItem) => void;
}) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  const [notesOpen, setNotesOpen] = useState(Boolean(item.notes));
  const [draft, setDraft] = useState(item.notes ?? "");

  function save(patch: TrackerPatch, optimistic: Partial<TrackerItem>) {
    const before = item;
    onSaved({ ...item, ...optimistic });
    setError(null);
    start(async () => {
      const res = await saveObligation(item.obligation_id, patch);
      if (res.ok) onSaved(res.item);
      else {
        onSaved(before);
        setError(res.message);
      }
    });
  }

  const para = item.current_paragraph_id ?? item.paragraph_id;
  return (
    <li className="grid gap-x-5 gap-y-3 px-5 py-4 md:grid-cols-[4.5rem_minmax(0,1fr)_13rem]">
      <Link
        href={`/documents/${item.document_id}?para=${para}`}
        className="figures self-start pt-0.5 font-sans text-sm font-bold text-ink-soft underline decoration-ink/20 underline-offset-4 hover:text-stamp md:text-right"
        aria-label={`Read paragraph ${item.para_no.replace(/#\d+$/, "")}`}
      >
        {item.para_no.replace(/#\d+$/, "")}
      </Link>

      <div className="min-w-0">
        <p className={`reading text-[1.02rem] leading-relaxed ${item.status === "not_applicable" ? "text-ink-faint line-through decoration-ink/30" : "text-ink"}`}>
          {item.action}
        </p>
        <p className="mt-2 flex flex-wrap gap-1.5 text-[0.8rem]">
          <span className="rounded-full border border-ink/15 px-2 py-0.5 text-ink-soft">{item.actor}</span>
          {item.deadline_text && (
            <span className="rounded-full bg-highlight/50 px-2 py-0.5 text-ink">{item.deadline_text}</span>
          )}
          {item.applies_to
            .filter((t) => !item.actor.toLowerCase().startsWith(typeLabel(t).toLowerCase().slice(0, 4)))
            .map((t) => (
            <span key={t} className="rounded-full border border-guilloche/40 px-2 py-0.5 text-guilloche">
              {typeLabel(t)}
            </span>
          ))}
        </p>
        {item.paragraph_changed && (
          <p className="redtape-edge mt-3 rounded-r-lg px-3 py-2 text-sm text-ink">
            This paragraph was amended after the obligation was approved.{" "}
            <Link href={`/documents/${item.document_id}?para=${para}`} className="font-semibold text-redtape underline decoration-1 underline-offset-4">
              Read the current wording
            </Link>
          </p>
        )}
        {notesOpen ? (
          <form
            className="mt-3"
            onSubmit={(e) => {
              e.preventDefault();
              save({ notes: draft }, { notes: draft.trim() || null });
            }}
          >
            <label className="sr-only" htmlFor={`notes-${item.obligation_id}`}>
              Notes
            </label>
            <textarea
              id={`notes-${item.obligation_id}`}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={2}
              maxLength={4000}
              placeholder="Who is doing what, evidence, links…"
              className="notesheet block w-full resize-y rounded-lg border border-rule px-3 py-2 pl-8 text-[0.95rem] text-ink placeholder:text-ink-faint"
            />
            <div className="mt-1.5 flex items-center gap-3 text-sm">
              <button
                type="submit"
                disabled={pending || draft === (item.notes ?? "")}
                className="rounded-lg bg-ink px-3 py-1.5 font-medium text-paper disabled:opacity-40"
              >
                Save note
              </button>
              <span className="text-ink-faint">Only your organisation sees notes.</span>
            </div>
          </form>
        ) : (
          <button
            type="button"
            onClick={() => setNotesOpen(true)}
            className="mt-2 text-sm text-guilloche underline decoration-1 underline-offset-4 hover:text-ink"
          >
            Add a note
          </button>
        )}
        {error && (
          <p role="alert" className="mt-2 text-sm text-redtape">
            {error}
          </p>
        )}
      </div>

      <div className="flex flex-wrap gap-2 md:flex-col md:items-stretch">
        <label className="sr-only" htmlFor={`status-${item.obligation_id}`}>
          Status
        </label>
        <select
          id={`status-${item.obligation_id}`}
          value={item.status}
          disabled={pending}
          onChange={(e) => {
            const status = e.target.value as TrackerStatus;
            save({ status }, { status });
          }}
          className={`rounded-lg border-2 bg-paper px-3 py-1.5 text-sm font-semibold ${STATUS_STYLE[item.status]}`}
        >
          {TRACKER_STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
        <label className="sr-only" htmlFor={`owner-${item.obligation_id}`}>
          Owner
        </label>
        <select
          id={`owner-${item.obligation_id}`}
          value={item.owner_user_id ?? ""}
          disabled={pending}
          onChange={(e) => {
            const id = e.target.value || null;
            const m = members.find((x) => x.user_id === id);
            save({ owner_user_id: id }, { owner_user_id: id, owner_name: m ? (m.name ?? m.email) : null });
          }}
          className="rounded-lg border border-rule bg-paper px-3 py-1.5 text-sm text-ink"
        >
          <option value="">No owner</option>
          {members.map((m) => (
            <option key={m.user_id} value={m.user_id}>
              {m.name ?? m.email}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1.5 text-sm text-ink-soft">
          Due
          <input
            type="date"
            value={item.due_date ?? ""}
            disabled={pending}
            onChange={(e) => {
              const due = e.target.value || null;
              save({ due_date: due }, { due_date: due });
            }}
            className="figures rounded-lg border border-rule bg-paper px-2 py-1 text-sm text-ink"
          />
        </label>
        {item.recurrence && (
          <span className="rounded-full border border-guilloche/40 px-2.5 py-0.5 text-xs text-guilloche" title="Read from the paragraph's own words">
            Repeats {item.recurrence}
          </span>
        )}
        {pending && <span className="text-xs text-ink-faint">Saving…</span>}
      </div>
    </li>
  );
}
