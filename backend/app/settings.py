"""Application settings, read from the environment and an optional repo-root `.env`.

Variable names and defaults follow impl §2.3. Complex values (ALLOWED_USERS, *_ARGS,
GMAIL_PULSE_TO) are JSON in the environment.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field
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
    frontend_origin: str = "http://localhost:3000"

    # --- Claude (worker only) ---
    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5-5"

    # --- sources ---
    # "yaml": only config/sources.yaml entries are citable. "corpus": DEV ONLY, tier-1 (official) corpus URLs are citable
    # until the owner supplies the M1 list. With "yaml" and an empty sources.yaml the loop falls back to "corpus".
    sources_mode: Literal["yaml", "corpus"] = "yaml"

    # --- auth ---
    google_client_id: str = ""
    allowed_users: dict[str, Literal["support", "approver"]] = Field(default_factory=dict)

    # --- MCP (worker only) ---
    mcp_mode: Literal["live", "mock"] = "live"
    mcp_gdocs_command: str = "node"
    mcp_gdocs_args: list[str] = Field(default_factory=list)
    mcp_gmail_command: str = "node"
    mcp_gmail_args: list[str] = Field(default_factory=list)
    gdoc_pulse_doc_id: str = ""
    gmail_pulse_to: list[str] = Field(default_factory=list)

    # --- weekly loop ---
    reviews_csv_path: str = "./data/incoming/reviews.csv"
    weekly_cron: str = "0 9 * * mon"  # interpreted in tz_name


settings = Settings()
