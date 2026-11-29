# Data sources

Every source document RegLens indexes is listed here with its official URL. Raw files are
downloaded into `data/raw/` (gitignored) and are never committed; the app always links back
to the official RBI page.

RegLens is a research assistant, not legal advice.

## Scraping policy

- Check `robots.txt` and the site terms before scraping (record the date checked below).
- One request every few seconds, a generic User-Agent, cached responses, only new files
  downloaded (compared by listing entry and file hash).

| Checked on | robots.txt / terms notes |
|---|---|
| 2026-11-28 | `www.rbi.org.in/robots.txt` returns **418 "Unauthorised Access"** to non-browser clients, so there are no rules to read. Under RFC 9309 a 4xx means "unavailable", so crawling is permitted. The RSS feed (`/notifications_rss.xml`) and notification detail pages return 200 to our honest User-Agent |
| 2026-11-28 | `rbidocs.rbi.org.in` (PDF host) serves a JavaScript **bot-challenge page** for robots.txt and PDFs. We do **not** solve or bypass it. PDFs are downloaded by hand in a browser into `data/raw/inbox/` and attached with `reglens-ingest import-inbox` |
| _todo_ | Read the site's terms of use / disclaimer page and note anything about reuse |

### How importing works

1. `reglens-ingest import-feeds` (daily): reads the RSS feed, fetches each **new** detail page
   (3 s apart, cached), stores the document with its official URL and PDF link. One PDF attempt per
   run; if blocked, the rest wait for a manual download. Every run is logged in `jobs`.
2. `reglens-ingest add-url <detail URL>`: backfill specific documents (the MVP set below).
3. `reglens-ingest needs-files`: lists MVP-topic documents still missing their PDF.
4. `reglens-ingest import-inbox`: attaches PDFs saved in `data/raw/inbox/` (matched by RBI's
   filename, deduped by sha256).
5. `reglens-ingest parse [ID ...]`: splits documents into numbered paragraphs. Uses the HTML
   page when it carries the full text (master directions), else the PDF.
6. `reglens-ingest parse-report ID --out data/reports/<name>.md`: a dump to hand-check against
   the official page; record what you checked in `eval/parsing/*.toml`.
7. `reglens-ingest embed`: chunk and embed new paragraphs (also after approving amendments).

### Amendments and versions

Amendment links go to a **review queue**; nothing is trusted until a person approves it.

- `reglens-ingest amendments footnotes DOC`: links from a consolidated direction's footnotes
  ("Amended vide circular X dated D"). The most reliable source: RBI names the paragraph.
- `reglens-ingest amendments backfill DOC`: import the circulars those footnotes name.
- `reglens-ingest amendments extract DOC [--llm]`: read a new amending circular's text (rules,
  LLM fallback whose evidence must be quoted verbatim).
- `reglens-ingest review list | show ID | edit ID ... | approve ID... | reject ID --note ...`
- `reglens-ingest review approve-footnotes DOC`: approve all pending footnote links at once.

Approving builds versions where the old text is known ("Deleted portion read as: ...") or the
new text is given (circulars). Where the earlier wording is unknown, questions about earlier
dates get a "history gap" warning instead of a guess.

Measured on the KYC Master Direction (28 Nov 2026), circular-text extraction vs its footnotes,
on circulars whose changes are in their own text: same-branch precision 65%, recall 42%
(exact paragraph: 30% / 13%). Misses come from renumbering since older circulars, section-level
summaries, and annex-only circulars (78 of 133 changes are in annex PDFs we can't download).
`uv run python -m reglens_eval.amendment_eval --doc 11`

## MVP documents

Fill in while collecting the MVP documents by hand (Week 0). Confirm current official titles
on rbi.org.in.

### KYC

| Ref no. | Title | Type | Issued | Official URL | Amends |
|---|---|---|---|---|---|
| | | | | | |

### Digital lending

| Ref no. | Title | Type | Issued | Official URL | Amends |
|---|---|---|---|---|---|
| | | | | | |

### Payment aggregators / payment gateways

| Ref no. | Title | Type | Issued | Official URL | Amends |
|---|---|---|---|---|---|
| | | | | | |

### Prepaid payment instruments (PPIs)

| Ref no. | Title | Type | Issued | Official URL | Amends |
|---|---|---|---|---|---|
| | | | | | |

## Amendment chains

Ground truth for amendment extraction. One entry per amended paragraph:
`<target doc> para <n>  <-  <amending doc> (<action>, effective <date>)`.

## Obligations

Who must do what, by when, under which paragraph. Extracted only from consolidated texts
(master directions and master circulars): an amending circular's duties reach the
consolidated text once its amendment is approved, so reading it too would queue duplicates.

1. `reglens-ingest obligations extract DOC [--llm]`: the rules pick sentences that bind
   someone ("shall", "must", "is required to"), skip definitions and duties of government
   bodies, and guess the actor and any deadline ("within 30 days", "at least once in every
   two years"). With `--llm` a free model rewrites each into one short tracker line; the
   rewrite is dropped (rule wording kept) unless it quotes the paragraph word for word and
   keeps every number.
2. Everything is `pending_review`. `obligations list`, then `approve`, `edit` (actor, action,
   deadline, applies_to) or `reject --note`. Only approved obligations reach trackers.
3. `--redo` replaces only unreviewed ones; decisions are never re-proposed.
4. When a paragraph is later amended, its obligation stays attached to the version it was
   checked against and the tracker flags "paragraph amended since" with a link to the new
   wording.

The daily worker runs step 1 (rules only, unless `WORKER_USE_LLM=true`) for newly parsed
consolidated documents.
