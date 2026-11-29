# RegLens: Handoff Context for the Coding Session

Read this first, then `RegLens-project-plan.md` (the full plan) for detail.

## 1. About me (the developer)
- Final-year B.Tech AI & ML student (graduating 2027), GGSIPU USAR, Delhi.
- Full-stack developer: TypeScript, Next.js, React, Tailwind, Node/Express/Fastify, PostgreSQL, Prisma, MongoDB, Docker, GitHub Actions. Python basics.
- **Newer to:** FastAPI, RAG internals (hybrid search, re-ranking, evaluation), PDF parsing. Explain RAG choices briefly as you go so I can defend them in interviews.
- Goal: a fintech RAG + full stack + DevOps project that gets me shortlisted for **AI engineer / full-stack / fintech** internships and jobs.
- Previous project: SentinelScan (Next.js + Fastify + Prisma + Postgres + Claude API, 416 tests).
- **Order: RegLens first, then Prepwise** (plan in `codes/prepwise/`). Reuse the same stack so setup carries over.

## 2. The project in one paragraph
**RegLens** imports RBI publications (circulars, notifications, master directions) every day, splits them into numbered paragraphs, tracks **amendments and versions with effective dates**, and answers questions with **paragraph-level citations**, saying "not covered" when unsupported. It filters by business type (payment aggregator, digital lender/NBFC, PPI issuer, bank), sends **weekly change digests**, and extracts obligations into a **tracker** that each organisation manages. MVP covers 4 topics: KYC, digital lending, payment aggregators, PPIs. It's a research assistant, not legal advice.

## 3. Decisions already made (don't reopen unless I ask)
| Area | Decision |
|---|---|
| Frontend | Next.js + TypeScript + Tailwind, Vercel Hobby |
| Backend | **FastAPI (Python)** |
| Database | **PostgreSQL + pgvector** (one database for documents, vectors, full-text, jobs). Neon free tier or Postgres on the VM. **No separate vector database** |
| Jobs | APScheduler + jobs table in Postgres. **No Redis** |
| Parsing | PyMuPDF (text) + pdfplumber (tables) |
| Embeddings | Local sentence-transformers model on CPU (e.g. bge-small-en-v1.5). Store the model version with every vector |
| Re-ranker | Local cross-encoder (e.g. bge-reranker-base), optional if too slow |
| Retrieval | Paragraph chunks with heading path → filters (date, topic, business type) → pgvector + full-text → Reciprocal Rank Fusion → re-rank → top 5–8 |
| LLM | **Pluggable provider interface.** Dev: Gemini or Groq free tier. Claude optional. Output must be JSON with citations, validated |
| Auth | Auth.js. Organisations with `admin` / `member`. **Row-level security** on organisation data (tracker, notes, question logs). Regulations are shared |
| Email | Resend free tier or Gmail SMTP |
| Hosting | Oracle Cloud Always Free VM + Docker Compose. Fallback: Render free + Neon |
| Cost | **Must stay free.** Flag anything that costs money before using it |

## 4. Hard rules
1. **Every answer claim cites a paragraph ID that was in the retrieved context**, or the answer is rejected. Abstain when support is weak.
2. **Never silently use superseded text.** Date filtering on `effective_from` / `effective_to`, superseded warnings.
3. **Amendment links and extracted obligations go to a review queue** before they're trusted.
4. **Polite scraping**: respect robots.txt, a few seconds between requests, generic User-Agent, cache, download only new files.
5. **Raw downloads are gitignored** (`data/raw/`). Store official URLs and link back.
6. **Evaluation discipline**: 150–200 question test set, 60/40 dev/held-out split, tune only on dev. Retrieval metrics block in CI; LLM-judged metrics are nightly and non-blocking.
7. "Research assistant, not legal advice" shown with every answer. Never send tracker notes to an LLM.
8. Keep it simple: no Kubernetes, Kafka or microservices.
9. **Never add Co-Authored-By or Claude attribution lines.** I do all commits, pushes and PRs myself. Tell me when something is ready to commit.

## 5. MVP build order
1. Repo: `web/`, `api/`, `ingest/`, `eval/`, `infra/`, `data/raw/` (gitignored). GitHub Actions lint + tests. `DATA.md`.
2. Schema (see plan C1): documents, paragraphs, amendments, chunks, obligations, org_obligations, questions/answers, feedback, ingest_runs/jobs, eval_runs.
3. Scraper for RBI listings + downloads (re-runnable, hash-based dedupe).
4. Paragraph parser with official numbering, heading paths, tables. Parsing check on ~20 pages.
5. Embeddings + full-text + hybrid search + RRF + re-ranker. Retrieval eval (Recall@5, MRR@5) on the dev set.
6. Answering: JSON citations, validation, abstention, as-of date filtering.
7. Amendment extraction (regex first, LLM fallback) + review queue + versions.
8. Next.js UI: ask, citations, source viewer, filters. Auth + organisations.
9. Obligations extraction + tracker with RLS, weekly digest, admin/health dashboard. Deploy.
10. CI quality gate, held-out test run, README with real numbers.

## 6. Current status (as of 28 Nov 2026)
- **Nothing is built yet.** No repo exists.
- Week 0 (talking to potential users, competitor check, collecting the MVP documents and amendment chains, starting the test set) is not done yet. I'm doing it alongside the first coding steps.

## 7. Suggested first task
Set up the repo (step 1), then the schema (step 2), then the polite scraper with tests (step 3). Ask before adding any paid service or a dependency outside the stack above.
