# RegLens

RBI regulation tracker and research assistant for Indian fintech compliance teams. It imports
RBI publications every day, splits them into numbered paragraphs, keeps every version of a
paragraph with its effective dates, and answers questions with a citation to the exact
paragraph on every claim, or says "not covered" instead of guessing.

> **RegLens is a research assistant, not legal advice.** Always check the official RBI source.

**Live:** [reg-lens-mu.vercel.app](https://reg-lens-mu.vercel.app) (the free API sleeps
overnight; during Indian working hours a scheduled ping keeps it awake).

**Coverage today:**

- KYC: the Commercial Banks and NBFC KYC Directions, 2025 (updated to 27 Nov 2026), which
  replaced the 2016 KYC Master Direction when RBI repealed it on 28 Nov 2025 (RBI/2025-26/101).
  The 2016 direction, its amending circulars and 142 reviewed changes are kept for questions
  about earlier dates and never used for later ones. KYC directions for other kinds of bank
  (small finance, payments, regional rural, co-operative), AIFIs and ARCs aren't covered yet.
- Digital lending: Chapter III of the NBFC and the Commercial Banks Credit Facilities
  Directions, 2025, which replaced the Digital Lending Directions, 2025 when RBI withdrew
  them on 28 Nov 2025 (RBI/2025-26/100, Annex item 43; kept for earlier dates). The rest of
  both Credit Facilities directions is indexed too.
- Fair conduct: NBFC Responsible Business Conduct Directions, 2025 (fair practices, Key
  Fact Statements, recovery conduct).
- Outsourcing: NBFC and Commercial Banks Managing Risks in Outsourcing Directions, 2025.
- Fraud risk: NBFC and Commercial Banks Fraud Risk Management Directions, 2026.
- Regulation of Payment Aggregators Directions, 2025 (updated to 11 Nov 2026)
- Master Directions on Prepaid Payment Instruments, 2021 (updated to 30 Sep 2026)

Anything outside them gets "not covered". Sources are listed in [DATA.md](DATA.md).

## Results

Measured 29 Nov 2026 on the **dev** set: 47 questions written while building the system
(40 answerable across the four directions, 7 deliberately out of scope). Dev numbers are
optimistic by construction: the system was tuned on them.

| What | Result |
|---|---|
| Retrieval: right paragraph in the top 5 (hybrid search) | **83.8%** (95% CI 72-94%), MRR@5 0.69 |
| Retrieval: vector only / keyword only | 85.0% / 67.5% |
| Answerable questions answered | **92.5%** (37 of 40) |
| Answers citing a correct supporting paragraph | **91.9%** (34 of 37) |
| Out-of-scope questions declined ("not covered") | **100%** (7 of 7) |
| Declines that were right to decline | 70% (7 of 10: three answerable questions were declined) |
| Answer time, median / 95th percentile | 1.0 s / 1.9 s (Gemini Flash-Lite, free tier) |
| Cost | $0 (free LLM tiers; local ONNX embeddings) |
| API memory in production | ~280 MB (fits Render's free 512 MB) |

**Held-out test** (run once, 30 Nov 2026, commit `8ee70f6`; nothing was tuned on it):
24 questions across the four directions (21 answerable, 3 out of scope), written from the
document text and never tried on RegLens before this run.

| What | Result |
|---|---|
| Right paragraph in the top 5 (hybrid search) | **90.5%** (95% CI 76-100%) |
| Answerable questions answered | **95%** (20 of 21) |
| Answers citing a correct supporting paragraph | **95%** (19 of 20) |
| Out-of-scope questions declined | **100%** (3 of 3) |
| Declines that were right to decline | 75% (3 of 4) |

The misses: one answer cited the wrong paragraph (a UAPA unfreezing deadline), and one
answerable question was declined (PPI net worth). Caveat: Claude wrote these questions after
building the system, so they are weaker evidence than questions written blind by a
compliance reviewer. With 21 answerable questions one question is about 5 points, so treat
the dev and held-out numbers as the same level, not as a held-out improvement.

Also measured:

- **Amendment links** found automatically in amending circulars, against the direction's own
  footnotes: 65% precision / 42% recall on the right paragraph branch (30% / 13% exact). This
  is why every link goes through a human review queue before it changes a version.
- **Obligations:** 617 extracted from the four directions (178 of the KYC ones shortened by an
  LLM that must quote its source and keep every number). All are waiting for review; precision
  against hand labels isn't measured yet.

What moved the numbers (all on dev, so treat as tuning notes):

- Hybrid search (vectors + BM25-style full text, merged with Reciprocal Rank Fusion) beats
  keyword-only by 17 points.
- A cross-encoder re-ranker added no recall for about 5 s per question, so it's off.
- Running the embedding model through ONNX instead of PyTorch gave identical results at half
  the memory.
- Not searching amending circulars whose changes are already in the consolidated direction
  lifted hybrid Recall@5 from 82.6% to 87.0% (KYC only).
- Adding three more directions made keyword matches noisier ("account", "limit", "KYC" are
  everywhere): giving full text 0.3 of the vector list's weight in the rank merge took hybrid
  from 78.8% back to 86.5% on that 26-question set.

Every pull request that touches search, answering, parsing or the eval files runs a quality
gate ([eval/quality_gates.yaml](eval/quality_gates.yaml)): retrieval scores block the merge if
they fall; answer scores are measured nightly and reported.

## Chat and Slack

Every page has an **Ask RegLens** chat (bottom right): type a question, or `/reglens` and a
question as in Slack. It is the same pipeline as the ask box, not a free-form chatbot: the
directions in force are searched, the LLM writes only from the paragraphs found, every
citation and number is checked before anything is shown, and questions the directions don't
cover get "not covered". Each message is answered on its own; the conversation stays in the
browser tab.

`/reglens <question>` gives the same cited answers in any Slack channel, visible only to
the person who asked. Requests are signature-checked and replay-protected; setup takes five
minutes with the app manifest: see [slack/README.md](slack/README.md).

## How an answer is made

1. **Filter** to paragraphs in force on the chosen date, for the chosen business type.
   Superseded text is never a candidate.
2. **Search** two ways (pgvector embeddings for meaning, Postgres full text for exact terms like
   "V-CIP" or reference numbers) and merge the rankings.
3. **Decline early** when nothing is close enough (similarity threshold tuned on dev).
4. **Answer** with a free LLM that must return JSON claims, each citing source labels. Every
   cited label must be a retrieved paragraph, every number in a claim must appear in its source,
   or the answer is retried once and then refused.
5. **Show** the cited paragraphs, their dates, any later amendments, and a link to rbi.org.in.

## Layout

| Folder | What |
|---|---|
| `web/` | Next.js + TypeScript + Tailwind frontend |
| `core/` | Shared settings, SQLAlchemy models, Alembic migrations |
| `api/` | FastAPI backend (retrieval, answering, tracker) |
| `ingest/` | Polite RBI scraper, PDF/HTML parsing, amendment extraction |
| `eval/` | Test set, retrieval/answer metrics, CI quality gate |
| `infra/` | Docker Compose (local Postgres + pgvector), production Dockerfile and compose |
| `data/raw/` | Downloaded files (gitignored) |

## Local setup

Requires [uv](https://docs.astral.sh/uv/), Node 24 and Docker.

```powershell
docker compose -f infra/docker-compose.yml up -d
uv sync
uv run alembic upgrade head
uv run pytest
uv run uvicorn reglens_api.main:app --reload
```

Pipeline (see [DATA.md](DATA.md)):

```powershell
uv run reglens-ingest import-feeds      # daily: new RBI notifications
uv run reglens-ingest parse             # documents -> numbered paragraphs
uv run reglens-ingest embed             # paragraphs -> chunks + vectors (local bge-small)
uv run python -m reglens_eval.retrieval_eval --split dev
```

Try retrieval: `http://127.0.0.1:8000/search?q=maximum balance in a small account`.

Answering (`POST /ask`) uses free LLM APIs only: Gemini, Groq (Qwen, gpt-oss), OpenRouter
`:free` models, or Ollama locally. Set one key in `.env`, or several plus `LLM_CHAIN`
for automatic fallback when a free limit runs out (see [DEPLOY.md](DEPLOY.md)):

```powershell
uv run python -m reglens_core.answering.check      # key works? which models?
uv run python -m reglens_eval.abstention            # tune the refusal threshold (dev only)
uv run python -m reglens_eval.answer_eval --split dev
```

Every claim in an answer cites paragraphs that were retrieved; answers that fail validation
are refused, and questions the index doesn't cover get "not covered". The sources are always
returned, so you can check them yourself.

### Web app

```powershell
cd web; npm install; npm run dev
```

Copy `web/.env.example` to `web/.env.local`. `INTERNAL_API_SECRET` must match the one in the
repo-root `.env`: the Next.js server signs a short-lived token with it to tell the API who is
signed in, and browsers never see it. Generate one with
`python -c "import secrets; print(secrets.token_urlsafe(48))"`, and `AUTH_SECRET` with
`npx auth secret`.

Asking questions works without signing in. Sign-in (for organisations and shared history)
uses Google and GitHub through Auth.js. Both are free; set up either or both, and the sign-in
page shows only the ones configured:

- **Google:** console.cloud.google.com > APIs & Services > Credentials > Create credentials >
  OAuth client ID > Web application. Authorised redirect URI:
  `http://localhost:3000/api/auth/callback/google`. Put the ID and secret in
  `AUTH_GOOGLE_ID` / `AUTH_GOOGLE_SECRET`.
- **GitHub:** github.com/settings/developers > New OAuth App. Homepage
  `http://localhost:3000`, callback URL `http://localhost:3000/api/auth/callback/github`.
  Put them in `AUTH_GITHUB_ID` / `AUTH_GITHUB_SECRET`.

When deployed, add the production callback URLs (`https://<your-domain>/api/auth/callback/...`)
to the same apps.

### Tracker, digest and admin

Obligations come from the consolidated directions and wait for review like amendments do:

```powershell
uv run reglens-ingest obligations extract 11 [--llm]   # queue them (--llm writes short lines)
uv run reglens-ingest obligations list                 # then approve / edit / reject
```

Approved obligations appear in each organisation's tracker (`/tracker`), filtered by its
business type, with owner, status and notes per organisation (row-level security; notes never
go to an LLM). The weekly digest is at `/digest` and by email on Mondays:

```powershell
uv run reglens-ingest digest preview --type payment_aggregator   # writes data/outbox/
uv run reglens-worker --once weekly                              # EMAIL_BACKEND=file is a dry run
uv run reglens-worker                                            # the daily + weekly schedule
```

`/admin` shows import health, review queues, index freshness and answer times to the
emails in `ADMIN_EMAILS`. Deployment: [DEPLOY.md](DEPLOY.md).

## Out of scope

Legal opinions, coverage of all regulators, automatic "you are compliant" checks, anything that
reads a company's internal documents.
