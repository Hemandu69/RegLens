from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # 127.0.0.1 rather than localhost: on Windows, localhost can resolve to a WSL relay on ::1.
    database_url: str = "postgresql+psycopg://reglens:reglens@127.0.0.1:5432/reglens"

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # "onnx" (default): the same BGE models through ONNX Runtime (fastembed), about 300 MB,
    # which fits a 512 MB free host. "torch": sentence-transformers, needs the optional
    # `torch` extra (uv sync --extra torch) and about 600 MB.
    model_backend: str = "onnx"
    reranker_model: str = "BAAI/bge-reranker-base"
    # Off by default: on the 20-question dev set (28 Nov 2026) it added no Recall@5 and cost
    # ~5 s per question on CPU. Re-measure on the full test set before turning it on.
    reranker_enabled: bool = False

    # Answering, free providers only: gemini | groq | openrouter (":free" models) |
    # ollama (local) | none. Model names change often: leave llm_model empty for the default,
    # or check with `python -m reglens_core.answering.check`.
    llm_provider: str = "gemini"
    llm_model: str = ""
    # Fallback chain: comma-separated "provider:model[@daily_limit]", tried in order. When one
    # is rate-limited or hits its daily limit, the next answers. Overrides llm_provider.
    # e.g. "groq:qwen/qwen3.8-27b@900, gemini:gemini-3.5-flash-lite@200,
    #       openrouter:nvidia/nemotron-3-ultra-550b-a55b:free@45, ollama:qwen2.5:7b-instruct"
    llm_chain: str = ""
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    llm_timeout_seconds: float = 60.0
    # Reuse a validated answer when the question, date, filters and retrieved paragraphs
    # are identical. 0 switches the cache off.
    answer_cache_days: int = 30
    # Cost per million tokens, for the cost-per-question metric. 0 on free tiers.
    llm_price_in_per_mtok: float = 0.0
    llm_price_out_per_mtok: float = 0.0

    answer_top_k: int = 6
    # Abstain without calling the LLM when the best cosine similarity between the question
    # and any paragraph in force is below this. Tuned on the dev split only:
    # `uv run python -m reglens_eval.abstention`.
    abstain_min_similarity: float = 0.62
    # With the re-ranker on, its top score is the abstention signal instead. Dev split,
    # 28 Nov 2026: 0.05 kept 20/20 answerable and caught 9/10 not-covered questions before
    # the LLM; cosine similarity at 0.62 caught only 3/10.
    abstain_min_rerank_score: float = 0.05

    # Anonymous (signed-out) questions are logged under this organisation.
    demo_org_slug: str = "public-demo"
    # Shared by the Next.js server and this API to sign "who is calling" tokens. Never sent
    # to browsers. Generate with: python -c "import secrets; print(secrets.token_urlsafe(48))"
    internal_api_secret: SecretStr | None = None

    # Scraper politeness. Generic User-Agent, no personal details.
    scraper_user_agent: str = "RegLens/0.1 (research tool)"
    scraper_delay_seconds: float = 3.0
    data_dir: Path = Path("data")

    # Weekly digest email. "file" (default) writes each email to data/outbox/ and sends
    # nothing; "smtp" (e.g. Gmail with an app password, free) or "resend" (free tier) send.
    email_backend: str = "file"
    email_from: str = "RegLens <digest@localhost>"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr | None = None
    resend_api_key: SecretStr | None = None
    # Public address of the web app, used for links in emails.
    site_url: str = "http://localhost:3000"
    # Where the site's contact form delivers questions and feedback (the owner's inbox).
    contact_to: str = ""
    # Slack app (slash command /reglens). The signing secret from the app's Basic Information
    # page; unset, the endpoint answers 404 and does nothing.
    slack_signing_secret: SecretStr | None = None
    # Production: only the web app (which signs every call, signed in or not) may use /ask and
    # /search, so nobody can drain the free LLM quotas by calling the API directly.
    require_signed_requests: bool = False
    # The interactive API docs (/docs, /redoc, /openapi.json) map every endpoint: on for local
    # development only (API_DOCS=true), never in production.
    api_docs: bool = False
    # Questions per hour before /ask answers 429. Anonymous visitors are told apart by a
    # salted hash of their address made by the web server (the API never sees the address);
    # the last limit caps all anonymous use together, so a crowd can't drain the free quotas.
    ask_per_hour_anonymous: int = 30
    ask_per_hour_signed_in: int = 120
    ask_per_hour_all_anonymous: int = 600
    # AES-256-GCM key for sensitive free text at rest: tracker notes and contact-form
    # messages. 32 random bytes, base64. Generate with:
    #   python -c "import base64,os; print(base64.b64encode(os.urandom(32)).decode())"
    # Losing it makes those texts unreadable; changing it needs a re-encryption. Unset: they
    # are stored as plain text (local development).
    data_encryption_key: SecretStr | None = None
    # Emails of people who may open /admin (comma-separated).
    admin_emails: str = ""


settings = Settings()
