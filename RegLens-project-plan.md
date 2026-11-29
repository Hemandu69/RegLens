# RegLens: RBI Regulation Tracker and Research Assistant for Fintech Teams

Version 1. Build order: **RegLens first, then Prepwise** (Prepwise's plan is in `codes/prepwise/`).
Focus: **RAG + full stack + DevOps**, fintech domain, aimed at companies.

> Free tiers, website structures and document titles change. Check each one before relying on it. RegLens is a **research assistant, not legal advice**. Say so on every screen that shows an answer.

---

## Part A: The project

### A1. The problem
Every regulated Indian fintech (payment aggregators, lenders and their lending partners, prepaid wallet issuers, banks) must follow RBI rules. The rules live in hundreds of circulars, notifications and master directions on rbi.org.in. New circulars often **change one paragraph of an older document**, so the current rule is split across several PDFs. Compliance teams read each new circular by hand and track obligations in spreadsheets.

### A2. What RegLens does (one line)
It imports new RBI publications every day, keeps **every version** of each rule with its effective date, answers questions **with paragraph-level citations** (and says "not covered" when it can't find support), sends **weekly change digests** filtered by business type, and turns obligations into a **tracker** a compliance team can work from.

### A3. Why ChatGPT alone can't do this
| Need | Plain LLM | RegLens |
|---|---|---|
| Last week's circular | Not in its training data | Imported daily |
| "Which paragraph says this?" | Unreliable | Document, paragraph, date, link |
| Amended rules | Mixes old and new text | Versions, superseded warnings, "as of date" answers |
| "Does this apply to us?" | General answer | Filtered by business type |
| Ongoing tracking | None | Digests + obligations tracker |

### A4. Scope (start narrow)
MVP covers **4 topic areas** that matter most to fintechs:
1. **KYC** (the KYC master direction and its amendments)
2. **Digital lending**
3. **Payment aggregators / payment gateways**
4. **Prepaid payment instruments (PPIs / wallets)**

Check the current official titles of the governing documents on rbi.org.in when you collect them. Add more topics (and later SEBI and NPCI) only after the MVP evaluation is done.

---

## Part B: Features

### B1. MVP (must ship)
| # | Feature | Details |
|---|---|---|
| 1 | **Daily import** | Scheduled job checks the RBI notifications, master directions and master circulars listings, downloads new items, stores the original file + hash. Safe to re-run (no duplicates) |
| 2 | **Parsing by paragraph** | PDF/HTML → paragraphs with their official numbers (5.2, 5.2.1…), headings, footnotes. Tables kept as tables. Each paragraph gets a stable ID |
| 3 | **Document metadata** | Reference number, date, department, document type, topic, **which business types it applies to** (from the "addressed to" section, confirmed by you for MVP documents) |
| 4 | **Amendment links** | Detect "paragraph X of [document] is amended / substituted / inserted / deleted". Rules first (regex on standard RBI phrasing), LLM fallback with schema validation, and **every extracted link goes to a review queue** before it's trusted |
| 5 | **Versions with dates** | Each paragraph version has `effective_from` / `effective_to` and `superseded_by`. Consolidated "current text" built for the MVP topics |
| 6 | **Q&A with citations** | Hybrid search (pgvector + Postgres full-text) → merged with Reciprocal Rank Fusion → re-ranker → LLM answer. **Every sentence cites a paragraph.** Answers "not covered in the indexed documents" when support is weak |
| 7 | **"As of" date** | Ask about the rule as of a past date. Default is today. Superseded paragraphs are shown with a warning, never silently used |
| 8 | **Business-type filter** | User picks "payment aggregator", "NBFC / digital lender", "PPI issuer", "bank". Retrieval and digests are filtered by it |
| 9 | **Source viewer** | Click a citation → the paragraph highlighted in the document, with a link to the official RBI page |
| 10 | **Weekly digest** | Per business type: new and amended items, a short summary, obligations and deadlines, links. By email |
| 11 | **Obligations tracker** | Extracted obligations (who must do what, by when, under which paragraph) in a table. Teams assign an owner, status (to do / in progress / done / not applicable) and notes |
| 12 | **Accounts and organisations** | Sign-in, organisations, roles (`admin`, `member`). Each organisation sees only its own tracker data. Regulations themselves are shared and public |
| 13 | **Admin / health dashboard** | Last successful import, failed imports, review queue size, index freshness, cost and latency per question, evaluation results |

### B2. Phase 2
- More topics, then SEBI and NPCI circulars
- "What changed?" view: side-by-side diff of two versions of a paragraph
- Slack / Telegram digest
- Deadline reminders from the obligations tracker
- Export the tracker to CSV / Excel for audits
- Browser extension: highlight a paragraph on rbi.org.in and see its amendment history

### B3. Out of scope (say so in the README)
Legal opinions, coverage of all regulators, automatic "you are compliant" checks, anything that reads a company's internal documents.

---

## Part C: How it works

### C1. Data model (core tables)
| Table | Key columns |
|---|---|
| `documents` | id, ref_no, title, type, department, issued_on, url, file_hash, topics, applies_to[] |
| `paragraphs` | id, document_id, para_no, heading_path, text, is_table, effective_from, effective_to, superseded_by |
| `amendments` | source_document_id, target_document_id, target_para_no, action (amend/substitute/insert/delete), status (pending_review/approved/rejected), extracted_by (rule/llm) |
| `chunks` | paragraph_id, text, embedding (pgvector), tsvector, embedding_model_version |
| `obligations` | id, paragraph_id, actor, action, deadline, applies_to[], status (pending_review/approved) |
| `org_obligations` | org_id, obligation_id, owner, status, notes (row-level security by org) |
| `questions` / `answers` | query, filters, as_of, retrieved chunk IDs, answer, citations, latency, tokens, cost |
| `feedback` | answer_id, helpful (y/n), wrong_citation flag, comment |
| `ingest_runs` / `jobs` | job type, status, started/finished, error |
| `eval_runs` | git SHA, model versions, metrics JSON |

### C2. Retrieval and answering
1. **Split by paragraph, not fixed size.** RBI paragraphs are natural units. Very long ones are split with the paragraph number kept. Each chunk carries its heading path ("Chapter VI > 38 > 38.1").
2. **Filter first:** date (`effective_from <= as_of < effective_to`), topic, business type.
3. **Hybrid search:** embeddings (pgvector) + full-text (exact terms like "Video-based Customer Identification Process", "FLDG", reference numbers). Merge with Reciprocal Rank Fusion.
4. **Re-rank** the top ~30 with a cross-encoder, keep the top 5–8.
5. **Answer** with an LLM using **only** those paragraphs. Output is JSON: claims, each with paragraph IDs. Validate that every cited ID was in the context, else retry once, else escalate to "couldn't produce a supported answer".
6. **Abstain** when the re-ranker's best score is below a threshold tuned on the validation set, or the answer fails validation.
7. **Superseded check:** if a retrieved paragraph has a newer version, say so and use the newer one.

### C3. Obligation extraction
- Run on approved paragraphs in the MVP topics. LLM outputs `{actor, action, deadline, applies_to, paragraph_id}` checked against a schema.
- Clues for obligations: "shall", "must", "is required to", "not later than".
- **Everything goes to a review queue** for the MVP. Measure precision and recall on 50–80 paragraphs you label by hand.

### C4. Free stack
| Need | Choice | Notes |
|---|---|---|
| Frontend | Next.js + TypeScript + Tailwind on **Vercel Hobby** | |
| Backend | **FastAPI (Python)** | Python has the best PDF and RAG tooling. Same backend language as Prepwise |
| Database + vectors | **PostgreSQL + pgvector**, on the VM or **Neon** free tier (supports pgvector) | One database for everything |
| Server | **Oracle Cloud Always Free VM** with Docker Compose. Fallback: Render free + Neon | |
| Jobs | **APScheduler + jobs table** in Postgres | No Redis |
| PDF parsing | **PyMuPDF** for text, **pdfplumber** for tables | Free, local |
| Embeddings | **Local open model** via sentence-transformers (for example `bge-small-en-v1.5` or an `e5` model) on CPU | Free, no data leaves the server. Store the model version with every vector |
| Re-ranker | **Local cross-encoder** (for example `bge-reranker-base`) on CPU | Measure its latency. Make it optional if too slow on the free VM |
| LLM for answers | **Pluggable provider.** Development: **Gemini free tier** or **Groq free tier**. Optional: Claude API if you have credits | The RBI documents are public, but **users' questions may not be**. Show a notice about which provider processes questions, and never send a company's tracker notes to an LLM |
| Auth | Auth.js (NextAuth) | |
| Email digest | **Resend** free tier or Gmail SMTP | |
| CI/CD | GitHub Actions (public repo) | |
| Monitoring | UptimeRobot + Sentry free plan. Question logs in Postgres | Langfuse (open source) is an optional phase-2 add-on for LLM tracing |

**Expected cost: ₹0/month** for a small pilot, within free-tier limits.

### C5. Architecture
```
 rbi.org.in --(daily, polite import job)--> raw files + hashes
                                               |
                     parse -> paragraphs -> metadata -> amendment links -> review queue
                                               |
                         chunks + embeddings (pgvector) + full-text index
                                               |
 Next.js (Vercel) --> FastAPI --> retrieve (filters + hybrid + RRF + re-rank)
        ^                          --> LLM answer (JSON) --> citation validation --> answer / abstain
        |                          --> obligations tracker (RLS per org)
        +------ weekly digest job --> email
```

### C6. Being polite to the RBI website
- Check `robots.txt` and the site's terms before writing the scraper.
- One request every few seconds, a descriptive User-Agent (generic, no personal details), cache everything, download only what's new (compare listing entries and file hashes).
- Store the official URL with every document and always link back to it.

---

## Part D: Evaluation

### D1. The test set (build it early, in week 1–2)
**150–200 questions** written from the MVP documents, each with: question, business type, as-of date, answerable (yes/no), supporting paragraph IDs, key points the answer must contain.

| Question type | Share | Example |
|---|---|---|
| Simple lookup | ~30% | "What is the cooling-off period for digital loans?" |
| Needs several paragraphs or documents | ~20% | "What must a lender disclose in the Key Fact Statement and when?" |
| Date-sensitive ("as of") | ~20% | "What was the rule on X as of 2023 vs now?" |
| Amended paragraph | ~10% | Question whose correct answer is in the amendment, not the original |
| Not covered (should abstain) | ~15% | Topics outside the indexed documents |
| Exact-term / reference-number lookups | ~5% | "What does circular RBI/20XX-XX/NN say about…" |

Split it **60% development / 40% held-out test**. Tune only on development. Run the test set once per milestone. Report bootstrap confidence intervals; with ~70 test questions, small differences are noise.

**A second reviewer**: ask a law, CA or CS student (or someone in compliance) to check 50 answers and mark citation correctness.

### D2. Metrics
| Stage | Metric |
|---|---|
| Parsing | Paragraph-number accuracy and table extraction on 20 hand-checked pages |
| Amendment links | Precision and recall on the hand-checked set |
| Retrieval | **Recall@5**, MRR@5, per question type |
| Answer | **Citation precision** (cited paragraph actually supports the claim), key-point coverage, groundedness |
| Dates | Accuracy on date-sensitive and amended questions |
| Abstention | Precision and recall of "not covered" |
| Obligations | Precision and recall vs hand labels |
| System | p50/p95 latency, cost per question, index freshness |

### D3. Comparisons to report
1. Embeddings only vs **hybrid** vs hybrid + re-ranker
2. Fixed-size chunks vs **paragraph chunks**
3. With vs without date filtering on the date-sensitive questions
4. A plain LLM with no retrieval, as the "why not ChatGPT" baseline

### D4. Quality gate in CI
Same approach as before: fixed eval files, pinned model versions, a reviewed `quality_gates.yaml` with minimum scores and allowed drops. Retrieval metrics are deterministic and **block** merges. LLM-judged metrics run nightly and are reported but don't block. The gate runs only when retrieval, prompt, parsing or eval files change.

---

## Part E: Before you write code

1. **Talk to 5–10 potential users**: compliance or legal people at fintechs (LinkedIn), and CA, CS or law students. Ask:
   - How do you find out about new RBI circulars today?
   - How do you check whether a paragraph has been amended?
   - How do you track obligations and deadlines?
   - What would make you trust an AI answer here?
2. **Competitor check**: Indian regtech products already exist. Write one paragraph on how RegLens differs (free, open, paragraph-level versions and citations, focused on fintech topics).
3. **Collect the MVP documents** for the 4 topics by hand first, including their amendments. Write down the amendment chain for each. This becomes your ground truth.
4. **Check `robots.txt` and terms** for rbi.org.in.
5. **Start the test set** (D1) while reading the documents. It's faster to write questions while the content is fresh.
6. **Repo setup**: `web/`, `api/`, `ingest/`, `eval/`, `infra/`, `data/raw/` (gitignored). GitHub Actions: lint + tests. A `DATA.md` listing every source document and its URL.

---

## Part F: Timeline (8 weeks, part-time)

| Week | Work |
|---|---|
| 0 | Part E: user conversations, competitor check, collect documents, amendment chains, start the test set |
| 1 | Repo, CI, schema, scraper for listings + downloads (polite, re-runnable) |
| 2 | Paragraph parser + table handling + metadata. Parsing check on 20 pages. Finish the test set |
| 3 | Embeddings, full-text, hybrid search + RRF, re-ranker. Retrieval metrics on the dev set |
| 4 | Answering with JSON citations, validation, abstention, date filtering. First full evaluation |
| 5 | Amendment extraction + review queue + versions. Date-sensitive evaluation |
| 6 | Next.js UI: ask, citations, source viewer, business-type filter, as-of date. Auth + organisations |
| 7 | Obligations extraction + tracker (RLS), weekly digest, admin/health dashboard. Deploy |
| 8 | CI quality gate, held-out test run, user feedback round, README with real numbers, demo video, resume update |

**If you fall behind, cut these first (last item = keep longest):** weekly digest → admin dashboard polish → re-ranker (keep hybrid) → obligations tracker → automatic amendment extraction (link amendments by hand for the MVP documents instead).
**Never cut:** paragraph-level citations, abstention, date handling for the MVP documents, the held-out test set, the disclaimer.

Then move to **Prepwise**. The FastAPI + Next.js + Postgres + Docker + CI setup carries over, so its first weeks go faster.

---

## Part G: Red flags and fixes

| Red flag | Fix |
|---|---|
| Looks like legal advice | "Research assistant, not legal advice" on every answer. Always link the official source |
| Confident wrong answers | Cited claims only, citation validation, abstention, all measured on the test set |
| Using superseded text | Versions with dates, superseded warnings, date-sensitive test questions |
| Missing new circulars | Daily import, freshness indicator, alert when an import fails |
| Bad PDF table parsing | Parsing check set. Tables stored as tables. Flag low-confidence parses |
| Amendment links wrong | Rules first, LLM fallback, human review queue, measured precision/recall |
| "Just another RAG chatbot" | Version tracking, date-aware answers, digests and the obligations tracker are the product. Q&A is one feature |
| Overclaiming coverage | State exactly which topics and documents are indexed. The UI shows coverage |
| Aggressive scraping | robots.txt, delays, caching, only new files |
| Privacy of user questions | Provider notice, no tracker notes sent to LLMs, question logs deletable per organisation |
| Overengineering | One VM, Postgres for vectors, search and jobs. No Kubernetes, no separate vector database |

---

## Part H: Resume and interviews

### H1. Resume bullet templates (fill in with real results only)
- Built **RegLens**, a RAG platform (Next.js, FastAPI, PostgreSQL + pgvector, Docker) that tracks RBI regulations with **paragraph-level citations and versioned, date-aware answers**.
- Designed hybrid retrieval (pgvector + full-text, Reciprocal Rank Fusion, cross-encoder re-ranking): **Recall@5 X% vs Y% for embeddings alone** on a 200-question test set.
- Handled amended regulations with paragraph versioning and "as of date" retrieval: **Z% accuracy on date-sensitive questions vs W% without it**.
- Automated daily ingestion and re-indexing with scheduled workers; a **CI quality gate** blocks retrieval regressions.
- Built an obligations tracker with row-level security per organisation, used by **N users** during a feedback pilot.

### H2. Score
| Version | Recruiter score |
|---|---|
| Built and measured, no users | **7.5/10** |
| With 5–10 real users giving feedback | **8.5–9/10** |

**ATS keywords:** RAG, LLM, embeddings, pgvector, hybrid search, BM25/full-text search, re-ranking, cross-encoder, RAG evaluation, document parsing, Python, FastAPI, Next.js, TypeScript, PostgreSQL, Docker, GitHub Actions, CI/CD, scheduled jobs, observability, fintech, regulatory compliance.

### H3. Interview questions to prepare
1. Why paragraph chunks instead of fixed-size chunks? Show the comparison.
2. Why hybrid search? Give an example the embeddings alone missed.
3. How do you handle a rule that was amended twice?
4. How do you stop the model citing a paragraph that doesn't support the claim?
5. How did you choose the abstention threshold?
6. Why not just give the documents to ChatGPT? (Show the no-retrieval baseline.)
7. How do you know the index is up to date? What happens when an import fails?
8. How would you scale this to SEBI, NPCI and IRDAI?
9. What did users tell you, and what did you change because of it?
