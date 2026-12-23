"""Runtime configuration, read from environment variables (and an optional .env file).

Secrets never leave the backend: the frontend only ever sees whether an
integration is configured, never the credential itself.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _serverless() -> bool:
    """True on Vercel (which sets VERCEL=1) or when forced with SPRINTO_SERVERLESS. There the code directory is
    read-only, only /tmp is writable, and an instance is paused between requests."""
    return bool(os.environ.get("VERCEL")) or _flag("SPRINTO_SERVERLESS")


def _default_db() -> str:
    return "/tmp/sprinto.db" if _serverless() else str(ROOT / "data" / "sprinto.db")


def _model(name: str | None) -> str:
    """The Groq model to use. A model name left over from another provider is ignored."""
    name = (name or "").strip()
    return name if name and not name.startswith("claude") else "openai/gpt-oss-120b"


# Every email Sprinto sends goes to this one address, whoever it is written for. Hard-coded on purpose: no setting,
# environment variable or request can point an email at a real prospect. Calendar invitations follow the same rule.
# Of every batch of websites, only this many get a prospect search and an email: the best by score. The rest stay
# scored and can be written to one at a time. It also keeps Hunter lookups inside a small monthly plan.
TOP_PICKS = 3
FIXED_RECIPIENT: str | None = "info@dayoneconsulting.in"

# Only for showing the AI cost in rupees. The rate of 17 December 2026, rounded; the page says which rate it used.
RUPEES_PER_DOLLAR = 92


@dataclass
class Settings:
    serverless: bool = field(default_factory=_serverless)
    db_path: str = field(default_factory=lambda: os.environ.get("SPRINTO_DB_PATH") or _default_db())
    # Shared hosted database (Turso / libSQL). When both are set, every server instance reads and writes the same
    # data (needed on Vercel, where instances otherwise each keep a private /tmp file). Names match what Vercel's
    # Turso integration sets; the LIBSQL_* names work too.
    turso_url: str | None = field(default_factory=lambda: os.environ.get("TURSO_DATABASE_URL") or os.environ.get("LIBSQL_URL") or None)
    turso_token: str | None = field(default_factory=lambda: os.environ.get("TURSO_AUTH_TOKEN") or os.environ.get("LIBSQL_AUTH_TOKEN") or None)

    # Postgres (e.g. Neon via Vercel's Storage tab, which sets DATABASE_URL / POSTGRES_URL). Only postgres:// URLs count.
    pg_url: str | None = field(default_factory=lambda: next(
        (v for v in (os.environ.get(k, "").strip() for k in ("DATABASE_URL", "POSTGRES_URL", "NEON_DATABASE_URL"))
         if v.startswith(("postgres://", "postgresql://"))), None))

    @property
    def shared_db(self) -> bool:
        return bool(self.pg_url) or bool(self.turso_url and self.turso_token)
    # LLM
    groq_api_key: str | None = field(default_factory=lambda: os.environ.get("GROQ_API_KEY") or None)
    llm_model: str = field(default_factory=lambda: _model(os.environ.get("SPRINTO_LLM_MODEL")))
    second_model: str = field(default_factory=lambda: (os.environ.get("SPRINTO_SECOND_MODEL") or "openai/gpt-oss-20b").strip())
    llm_disabled: bool = field(default_factory=lambda: _flag("SPRINTO_DISABLE_LLM"))
    llm_timeout: float = field(default_factory=lambda: float(os.environ.get("SPRINTO_LLM_TIMEOUT", "45")))
    # Contact discovery
    hunter_api_key: str | None = field(default_factory=lambda: os.environ.get("HUNTER_API_KEY") or None)
    # Email delivery (live sending requires an explicit opt-in on top of SMTP credentials)
    smtp_host: str | None = field(default_factory=lambda: os.environ.get("SMTP_HOST") or None)
    smtp_port: int = field(default_factory=lambda: int(os.environ.get("SMTP_PORT", "587")))
    smtp_user: str | None = field(default_factory=lambda: os.environ.get("SMTP_USER") or None)
    smtp_password: str | None = field(default_factory=lambda: os.environ.get("SMTP_PASSWORD") or None)
    smtp_from: str | None = field(default_factory=lambda: os.environ.get("SMTP_FROM") or None)
    # Reading real replies from the same mailbox (optional)
    imap_host: str | None = field(default_factory=lambda: os.environ.get("IMAP_HOST") or None)
    imap_user: str | None = field(default_factory=lambda: os.environ.get("IMAP_USER") or os.environ.get("SMTP_USER") or None)
    imap_password: str | None = field(default_factory=lambda: os.environ.get("IMAP_PASSWORD") or os.environ.get("SMTP_PASSWORD") or None)
    live_send: bool = field(default_factory=lambda: _flag("OUTREACH_LIVE_SEND"))
    # Google Calendar (OAuth refresh-token flow)
    google_client_id: str | None = field(default_factory=lambda: os.environ.get("GOOGLE_CLIENT_ID") or None)
    google_client_secret: str | None = field(default_factory=lambda: os.environ.get("GOOGLE_CLIENT_SECRET") or None)
    google_calendar_id: str = field(default_factory=lambda: os.environ.get("GOOGLE_CALENDAR_ID") or "primary")
    # CRM
    hubspot_token: str | None = field(default_factory=lambda: os.environ.get("HUBSPOT_ACCESS_TOKEN") or None)
    # Research
    web_research_enabled: bool = field(default_factory=lambda: not _flag("SPRINTO_DISABLE_WEB"))
    # Access: with a password set, the whole app sits behind a sign-in page
    password: str | None = field(default_factory=lambda: os.environ.get("SPRINTO_PASSWORD") or None)
    cron_secret: str | None = field(default_factory=lambda: os.environ.get("CRON_SECRET") or None)
    # Where prospects can reach the booking page. Vercel names its own address; elsewhere set SPRINTO_PUBLIC_URL.
    public_url: str | None = field(default_factory=lambda: (os.environ.get("SPRINTO_PUBLIC_URL") or (
        f"https://{os.environ['VERCEL_PROJECT_PRODUCTION_URL']}" if os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") else "")).rstrip("/") or None)
    # Worker
    worker_threads: int = field(default_factory=lambda: int(os.environ.get("SPRINTO_WORKERS", "4")))
    disable_worker: bool = field(default_factory=lambda: _flag("SPRINTO_DISABLE_WORKER"))

    @property
    def llm_enabled(self) -> bool:
        return bool(self.groq_api_key) and not self.llm_disabled

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from and self.live_send)


settings = Settings()


def reload_settings() -> Settings:
    """Re-read the environment (used by tests)."""
    global settings
    settings = Settings()
    return settings
