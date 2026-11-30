# Deploying RegLens for ₹0

Goal: a deployment that **keeps working without ever paying**. Free tiers change, so re-check
each row before you deploy (last checked 28 Nov 2026).

## The rules (read before adding any service)

1. **No free tier that expires.** Trials, starter credits and "free for 30 days" are paywalls
   with a timer. They are how a demo dies right before an interview.
2. **Hard caps, not overage billing.** When a free quota runs out, the service should stop or
   refuse writes, never send a bill.
3. **Data lives in one place that never expires (Neon).** Compute is disposable: if a host
   disappears, redeploy the container and nothing is lost.
4. **Degrade gracefully.** If the LLM quota is used up, the app still shows regulations,
   citations, versions and the tracker, and says "answering is paused, try later".
5. **No paid domain needed.** Use `*.vercel.app` and the host's default URL.

## Recommended setup

| Part | Service (free plan) | Why it's safe | Watch out for |
|---|---|---|---|
| Database + vectors | **Neon Free** | Doesn't expire, pgvector included, no overage billing: writes fail at the cap instead | 1 GB per project (enough for the 4 MVP topics, roughly 10k chunks ≈ tens of MB). Scales to zero after 5 min idle, so the first query takes a few seconds |
| Frontend | **Vercel Hobby** | Free, no expiry | Hobby is for **non-commercial** use. Fine for a portfolio and a feedback pilot; don't charge anyone |
| API | **Render Free web service** (Docker, `render.yaml`) | Free, no card. The API uses about 280 MB with the ONNX models, inside the 512 MB limit | Sleeps after 15 min idle, so the first request after that takes about a minute. No persistent disk (nothing needs one: data is in Neon). Background schedulers don't run while it sleeps |
| Daily import + weekly digest | **GitHub Actions cron** (`.github/workflows/jobs.yml`, public repo) | Free for public repos; runs `reglens-worker --once daily/weekly` straight against Neon | GitHub disables scheduled workflows after 60 days with no repo activity: any push resets it |
| Alternative for API + jobs | **Oracle Cloud Always Free VM** (`infra/docker-compose.prod.yml`) | Always on, runs the worker itself | Sign-up asks for a card for identity checks. Oracle reclaims idle Always Free VMs |
| LLM | **Fallback chain of free APIs** (`LLM_CHAIN`): Groq (Qwen, gpt-oss), Gemini, OpenRouter `:free` models (the free list changes often), and Ollama on the VM as the last resort | Only free providers are accepted; anything that could bill is refused at startup. When one is rate-limited or at its daily cap, the next answers | Each provider sees questions it answers, and free tiers may log or train on them. Gemini stops being free if billing is enabled on its Google project. One account per provider |
| Email digest | **Resend** with a domain you already own (verified in Resend), or **Gmail SMTP** with an app password | Free: Resend 100 emails/day, 3,000/month; Gmail about 500/day | Resend needs the sending domain verified (DNS records); Gmail needs 2-step verification |
| Errors / uptime | Sentry Developer, UptimeRobot Free | Free | — |

## Traps found while checking (don't use these)

| Service | Trap |
|---|---|
| **Render Free Postgres** | **Expires 30 days after creation**, then deleted after a 14-day grace period unless you upgrade. This is the SentinelScan-style lock-out. Use Neon instead |
| **Resend Free without a domain** | Only delivers to *your own* address. Fine if you already own and verified a domain; don't buy one for this, use Gmail SMTP instead |
| **Hugging Face Docker Spaces** | Docs still say free CPU, but 2026 reports and HF staff replies say Docker/Gradio Spaces now need PRO or credits |
| Railway, Fly.io, Koyeb paid tiers, Cloud Run | Trial credits or a billing account. Not free forever |

## Staying inside free LLM limits

In order of how much they save:

1. **Answer cache** (`ANSWER_CACHE_DAYS`): identical question + date + filters + retrieved
   paragraphs reuses the validated answer. No LLM call. Keeps working when every quota is
   used up.
2. **Refuse before the LLM**: low-relevance questions get "not covered" without a call (the
   re-ranker catches 9/10 on the dev set, cosine similarity 3/10).
3. **Fallback chain** (`LLM_CHAIN`): spreads questions over several free providers. Daily
   counts are kept in `llm_usage`, so the chain stops *before* a provider's daily cap.
4. **Ollama on the VM** as the last link: no limits, nothing leaves the server, but slow on
   CPU (expect 20-40 s per answer for a 7B model). `/health/llm` shows each link's state.

Score each model on its own before adding it to the chain:
`uv run python -m reglens_eval.answer_eval --provider groq:qwen/qwen3.8-27b`.

## Memory budget (measured 29 Nov 2026)

The models run through ONNX Runtime (`fastembed`) by default, not PyTorch:

| Setup | Memory | Notes |
|---|---|---|
| API image, idle | ~70 MB | models load on the first search |
| API after searches and an answer (ONNX, bge-small) | **~280 MB** | measured in Docker with `--memory=512m`: no out-of-memory kill |
| Same API with PyTorch (`MODEL_BACKEND=torch`) | ~600 MB | doesn't fit Render's 512 MB |
| Docker image | 1.8 GB (was 5 GB with PyTorch) | |

Search quality is unchanged: on the 23 answerable dev questions, ONNX and PyTorch give the
same Recall@5 (hybrid 82.6%, vector 89.1%), the same MRR and the same top-5 for every missed
question. The ONNX model is quantized, so vectors differ slightly: switching `MODEL_BACKEND`
gives a new index version and `reglens-ingest embed` re-embeds every chunk. The refusal
threshold (`ABSTAIN_MIN_SIMILARITY=0.62`) still keeps every answerable dev question.

The re-ranker stays off (`RERANKER_ENABLED=false`): it added no Recall@5 on dev.

## Step by step

Everything below is on free plans. Nothing here asks for a card except Oracle's identity check.

### 1. Database (Neon)

1. Create a Neon project (region: Singapore or Mumbai if offered). Copy the connection string
   and change its scheme to `postgresql+psycopg://`.
2. From your machine, with `DATABASE_URL` pointing at Neon in `.env`:
   ```
   uv run alembic upgrade head
   ```
   This enables pgvector and pg_trgm, creates the tables and the `reglens_app` role used by
   row-level security.
3. Load the documents: `reglens-ingest add-url ...`, `parse`, `amendments footnotes`, `embed`
   (see DATA.md). Then review amendments and obligations; nothing unreviewed reaches users.

### 2. API (Render, free, no card)

1. Render dashboard > **New > Blueprint**, pick the GitHub repo. Render reads `render.yaml`
   and creates the `reglens-api` web service on the free plan. (Or **New > Web Service** by
   hand: Language **Docker**, Root Directory empty, Dockerfile Path `infra/Dockerfile`,
   Docker Build Context `.`, no build or start command, Health Check Path `/health`.)
2. Fill in the environment variables it asks for: `DATABASE_URL` (Neon),
   `INTERNAL_API_SECRET` (any long random string; the same value goes into Vercel),
   your LLM keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `LLM_CHAIN`),
   `SITE_URL` (your Vercel address) and `ADMIN_EMAILS`. `REQUIRE_SIGNED_REQUESTS=true` is
   already set, so `/ask` and `/search` only answer the web app.
3. Deploy, then open `https://<service>.onrender.com/health`: it should say `{"status":"ok"}`.
   The service sleeps after 15 minutes without requests; the first visitor after that waits
   about a minute.

### 2b. Daily import and weekly digest (GitHub Actions)

Render's free service can't run the worker (it sleeps), so the jobs run in GitHub Actions:

1. GitHub repo > **Settings > Secrets and variables > Actions**.
2. **Secrets:** `DATABASE_URL`, and for email either `RESEND_API_KEY` (Resend) or
   `SMTP_USER` and `SMTP_PASSWORD` (a Gmail app password).
3. **Variables:** `RUN_JOBS_IN_ACTIONS=true`, `SITE_URL`, and once you want real emails
   (leave it unset for dry runs) `EMAIL_BACKEND=resend` with
   `EMAIL_FROM=RegLens <digest@your-verified-domain>`, or `EMAIL_BACKEND=smtp` with
   `EMAIL_FROM=RegLens <you@gmail.com>`.
4. **Actions > Scheduled jobs > Run workflow** (job `daily`) once to check it. It then runs
   every day at 07:00 IST and the digest every Monday at 08:00 IST.

### 2b-2. PDFs the importer can't download, and schema changes

rbidocs.rbi.org.in answers automated PDF downloads with a bot challenge (RegLens never tries
to get around it), and RBI's newer directions are PDF-only. When `/admin` shows "PDFs to
fetch by hand", or after a release with a new migration:

1. `uv run reglens-ingest needs-files` lists each PDF link. Open them in your browser and save
   them, with RBI's filenames, into `data\raw\inbox\`.
2. From the repository root run `.\scripts\update-production.ps1` and paste the Neon
   connection string when asked. It migrates the schema, attaches the PDFs and runs the
   daily job once (corrections, parsing, embedding, obligations), then lists anything still
   missing.

Repeals, and facts RBI's pages don't state (a PDF-only direction's date, which businesses it
binds), live in `ingest/src/reglens_ingest/corrections.py`; the daily job applies them.

### 2b-3. Keeping the API awake

`.github/workflows/keepalive.yml` pings `/health` every 10 minutes from 06:30 to 00:30 IST,
about 560 of Render's 750 free hours a month. Those hours are shared by every free service in
the Render workspace: if you run others, check the total, or set the repository variable
`KEEP_API_AWAKE=false`. The repository variable `API_URL` overrides the API address.

### 2c. Alternative: one VM (Oracle Cloud Always Free)

If you can get one (Oracle asks for a card for identity checks), a VM runs the API and the
worker together with HTTPS:

```
cd infra
API_HOST=141-148-1-2.sslip.io docker compose -f docker-compose.prod.yml up -d --build
```

`API_HOST` is the VM's public IP with dashes plus `.sslip.io`: free HTTPS with no domain.
Don't also turn on `RUN_JOBS_IN_ACTIONS`: use one scheduler.

### 3. Web app (Vercel Hobby)

1. Import the GitHub repo in Vercel and set **Root Directory** to `web`. Leave the Build
   Command on its default (no override): it must be `next build` or `npm run build`,
   never `npm build`.
2. Environment variables (Production): `API_URL=https://<service>.onrender.com`, `INTERNAL_API_SECRET`
   (the same value as the API's), `AUTH_SECRET`, and the Google / GitHub OAuth IDs and
   secrets. None of them start with `NEXT_PUBLIC_`, so none reach the browser.
3. In the Google and GitHub OAuth apps, add the production callback URLs:
   `https://<project>.vercel.app/api/auth/callback/google` and `.../github`.
4. Deploy, then sign in and open `/org` to create your organisation.

### 4. Monitoring

- UptimeRobot (free): an HTTP monitor on `https://<service>.onrender.com/health` and one on
  the web app. A frequent ping would also keep Render's free service from sleeping; check
  Render's current free-plan terms and instance-hour allowance before relying on that.
- `/admin` (emails in `ADMIN_EMAILS`): last import, failed jobs, review queues, index
  freshness, answer times and free-LLM use today.

## Before going live: checklist

- [ ] Neon project created; migrations run; documents loaded and embedded
- [ ] Amendment links and obligations reviewed (nothing unreviewed is shown to users)
- [ ] Render: `/health` answers; `REQUIRE_SIGNED_REQUESTS=true`; `API_DOCS` unset (so
      `/docs` and `/openapi.json` are 404); `DATA_ENCRYPTION_KEY` set (a copy kept safe),
      then `reglens-ingest encrypt-at-rest` run once (the update script does it)
- [ ] GitHub repository variable `API_URL` set (keeps the API awake; nothing else uses it)
- [ ] GitHub Actions: `RUN_JOBS_IN_ACTIONS=true` and secrets set; one manual `daily` run succeeded
- [ ] Vercel: `API_URL`, `INTERNAL_API_SECRET`, `AUTH_SECRET`, OAuth keys; no `NEXT_PUBLIC_` secrets
- [ ] OAuth apps have the production callback URLs
- [ ] `EMAIL_BACKEND=smtp` and a test digest (Actions > Scheduled jobs > `weekly`)
- [ ] LLM key set; provider notice visible on the ask page
- [ ] UptimeRobot pinging `/health`
- [ ] No card on file anywhere
