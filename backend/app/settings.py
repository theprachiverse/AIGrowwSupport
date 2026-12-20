"""Application settings, read from the environment and an optional repo-root `.env`.

Variable names and defaults follow impl §2.3. Complex values (ALLOWED_USERS, *_ARGS,
GMAIL_PULSE_TO) are JSON in the environment.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/settings.py -> repo root is two levels above `app/`.
_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env also carries frontend variables (NEXT_PUBLIC_*, NEXTAUTH_*)
    )

    # --- core ---
    app_env: Literal["dev", "eval", "prod"] = "dev"
    database_url: str = "postgresql+psycopg://groww:groww@localhost:5432/groww"
    tz_name: str = "Asia/Kolkata"
    frontend_origin: str = (
        "http://localhost:3000"  # one origin, or several separated by commas (e.g. prod + a Vercel alias)
    )

    # --- LLM providers (worker only) ---
    # "auto": use whichever of GROQ_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY are set, with per-agent routing and
    # automatic fallback to the next provider (see app/llm/routing.py). A single name pins every agent to that provider.
    llm_provider: Literal["auto", "anthropic", "gemini", "groq"] = "auto"
    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5-5"  # the Anthropic model
    gemini_api_key: str = ""
    gemini_model: str = (
        "gemini-3.5-flash-lite"  # probed: fast, correct, tool calls work. 2.5-flash is retired for new keys
    )
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"  # stronger Groq model (reviewer)
    groq_fast_model: str = "openai/gpt-oss-20b"  # cheap and quick (orchestrator, theme labels)
    # Optional per-agent override, JSON: {"reviewer": ["groq:openai/gpt-oss-120b", "gemini:gemini-2.5-flash"]}
    llm_routes: dict[str, list[str]] = Field(default_factory=dict)
    # Free-tier request budgets per minute; the client waits instead of provoking 429s. 0 disables the limiter.
    gemini_rpm: int = 10
    groq_rpm: int = 25
    llm_timeout_seconds: float = 60.0

    # --- sources ---
    # "yaml": only config/sources.yaml entries are citable. "corpus": DEV ONLY, tier-1 (official) corpus URLs are citable
    # until the owner supplies the M1 list. With "yaml" and an empty sources.yaml the loop falls back to "corpus".
    sources_mode: Literal["yaml", "corpus"] = "yaml"
    run_worker_in_api: bool = False  # RUN_WORKER_IN_API=true: one process (API + worker thread) for small free hosts
    rerank: bool = True  # RERANK=off: skip the cross-encoder reranker (about 380 MB less RAM; for small free hosts)
    index_dir: str = ""  # retrieval index directory; empty = data/prod_index if built, else data/index

    # --- auth ---
    google_client_id: str = ""
    allowed_users: dict[str, Literal["support", "approver"]] = Field(default_factory=dict)
    # LOCAL DEV ONLY: a non-empty email makes the API treat every loopback request as that user, with no Google sign-in.
    # Approvals are still recorded under this email and the hash-bound approval gate is unchanged. Refused unless
    # APP_ENV=dev (see _local_dev_user_is_dev_only), and ignored for any request that does not come from loopback.
    local_dev_user: str = ""
    local_dev_role: Literal["support", "approver"] = "approver"

    # --- MCP (worker only) ---
    mcp_mode: Literal["live", "mock"] = "live"
    # Remote MCP server (Streamable HTTP, e.g. the Railway service): when MCP_URL is set it is used for both Docs and Gmail
    # and the stdio command/args below are ignored. MCP_AUTH_TOKEN is the server's bearer token.
    mcp_url: str = ""
    mcp_auth_token: str = ""
    mcp_gdocs_command: str = "node"
    mcp_gdocs_args: list[str] = Field(default_factory=list)
    mcp_gmail_command: str = "node"
    mcp_gmail_args: list[str] = Field(default_factory=list)
    gdoc_pulse_doc_id: str = ""  # empty: the first approved doc action creates a Google Doc and later ones reuse it
    gdoc_pulse_title: str = "GrowwAI Weekly Product Pulse"
    gmail_send_enabled: bool = False  # off: the app only ever creates drafts; on: an approver may send a reviewed draft
    gmail_pulse_to: list[str] = Field(default_factory=list)
    gmail_allowed_domains: list[str] = Field(
        default_factory=list
    )  # empty: any domain; else a typed recipient must be on one

    # --- weekly loop ---
    reviews_csv_path: str = "./data/incoming/reviews.csv"
    weekly_cron: str = "0 9 * * mon"  # interpreted in tz_name
    play_store_fetch: bool = False  # true: a week with no stored reviews is read from the public Play Store page

    @field_validator("database_url")
    @classmethod
    def _driver_scheme(cls, v: str) -> str:
        """Railway (and most hosts) hand out `postgres://` or `postgresql://`; the app uses the psycopg 3 driver."""
        for plain in ("postgres://", "postgresql://"):
            if v.startswith(plain):
                return "postgresql+psycopg://" + v[len(plain) :]
        return v

    @property
    def frontend_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.frontend_origin.split(",") if o.strip()]

    @model_validator(mode="after")
    def _local_dev_user_is_dev_only(self) -> "Settings":
        if self.local_dev_user and self.app_env != "dev":
            raise ValueError("LOCAL_DEV_USER disables sign-in and is only allowed when APP_ENV=dev")
        return self

    @model_validator(mode="after")
    def _remote_mcp_needs_https_and_token(self) -> "Settings":
        if self.mcp_url and self.mcp_mode == "live" and self.app_env == "prod":
            if not self.mcp_url.startswith("https://"):
                raise ValueError("MCP_URL must be https:// in production")
            if len(self.mcp_auth_token) < 32:
                raise ValueError("MCP_AUTH_TOKEN (at least 32 characters) is required with MCP_URL in production")
        return self


settings = Settings()
