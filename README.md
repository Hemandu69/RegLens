# RegLens

RBI regulation tracker and research assistant for fintech teams. It imports RBI publications
daily, splits them into numbered paragraphs, tracks amendments and versions with effective
dates, and answers questions with paragraph-level citations (or says "not covered").

> **RegLens is a research assistant, not legal advice.** Always check the official RBI source.

MVP coverage: KYC, digital lending, payment aggregators / gateways, prepaid payment instruments.
Sources are listed in [DATA.md](DATA.md). Free hosting (and the free-tier traps to avoid) is in
[DEPLOY.md](DEPLOY.md).

## Layout

| Folder | What |
|---|---|
| `web/` | Next.js + TypeScript + Tailwind frontend |
| `core/` | Shared settings, SQLAlchemy models, Alembic migrations |
| `api/` | FastAPI backend (retrieval, answering, tracker) |
| `ingest/` | Polite RBI scraper, PDF/HTML parsing, amendment extraction |
| `eval/` | Test set, retrieval/answer metrics, CI quality gate |
| `infra/` | Docker Compose (Postgres + pgvector) |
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
