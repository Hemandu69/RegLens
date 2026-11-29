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
| API + daily jobs | **Oracle Cloud Always Free VM** (Docker Compose) | Real VM, enough RAM for local embedding/re-ranker models | Sign-up needs a card for identity checks (Always Free resources aren't charged). Oracle **reclaims idle Always Free instances** (95th-percentile CPU < 20% over 7 days). Treat the VM as disposable: data is in Neon, so a reclaimed VM is rebuilt from `infra/` in minutes |
| API fallback | **Render Free web service** | Free, no card | Sleeps after 15 min idle (about 1 min to wake), **512 MB RAM**, no persistent disk, and background schedulers don't run while it's asleep |
| Scheduled import fallback | **GitHub Actions cron** (public repo) | Free for public repos; runs `reglens-ingest import-feeds` straight against Neon | GitHub disables scheduled workflows after 60 days with no repo activity |
| LLM | **Fallback chain of free APIs** (`LLM_CHAIN`): Groq (Qwen, gpt-oss), Gemini, OpenRouter `:free` models (the free list changes often), and Ollama on the VM as the last resort | Only free providers are accepted; anything that could bill is refused at startup. When one is rate-limited or at its daily cap, the next answers | Each provider sees questions it answers, and free tiers may log or train on them. Gemini stops being free if billing is enabled on its Google project. One account per provider |
| Email digest | **Gmail SMTP** with an app password | Sends to anyone, free | ~500 emails/day; needs 2-step verification on the Gmail account |
| Errors / uptime | Sentry Developer, UptimeRobot Free | Free | — |

## Traps found while checking (don't use these)

| Service | Trap |
|---|---|
| **Render Free Postgres** | **Expires 30 days after creation**, then deleted after a 14-day grace period unless you upgrade. This is the SentinelScan-style lock-out. Use Neon instead |
| **Resend Free** | Without a verified domain it only delivers to *your own* address. A domain costs money, so use Gmail SMTP |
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

## Memory budget (measured 28 Nov 2026, laptop CPU)

| Setup | RAM (process) | Warm /search | Cold start |
|---|---|---|---|
| API + bge-small embeddings (default) | ~600 MB | 60-90 ms | ~11 s (model load) |
| + bge-reranker-base cross-encoder | ~2.4 GB | +5-9 s per question | +model load |
| Embedding job (782 chunks) | ~1.1 GB peak | 34 s for the KYC direction | |

- **Oracle VM**: fits comfortably, with or without the re-ranker.
- **Render free (512 MB)**: doesn't fit even without the re-ranker, because PyTorch alone is
  most of the 600 MB. If we ever need it, run the same BGE models through ONNX Runtime
  (e.g. `fastembed`, roughly 200-300 MB). That's a stack change: decide it only if needed.
- The re-ranker is **off by default** (`RERANKER_ENABLED=false`): on the dev set it added no
  Recall@5 for ~5 s per question. Re-measure on the full test set.
- PyTorch is installed from the CPU-only index (see `pyproject.toml`): the default Linux
  wheel bundles CUDA, several GB we'd never use.

## Before going live: checklist

- [ ] Neon project created; `DATABASE_URL` set on the API host and in GitHub Actions secrets
- [ ] `uv run alembic upgrade head` run against Neon
- [ ] Vercel project with only `NEXT_PUBLIC_*` values in the browser bundle
- [ ] LLM key set; provider notice visible on the ask page
- [ ] UptimeRobot pinging `/health`
- [ ] No card on file anywhere except Oracle identity verification
