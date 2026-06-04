"""Standalone configuration for the file-ingestion service.

All settings are read from environment variables (optionally loaded from a local
``.env`` file). No dependency on any external project — this module owns every
knob the pipeline needs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv() -> None:
    """Load simple KEY=VALUE pairs from a local .env into os.environ.

    Existing environment variables win, so exported values take precedence.
    """

    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parent.parent / ".env"):
        if not candidate.exists():
            continue
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value


_load_dotenv()


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def _env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    raw = os.environ.get(key)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Service configuration resolved from the environment."""

    # PostgreSQL connection URL (psycopg2 / SQLAlchemy form).
    database_url: str = _env(
        "DATABASE_URL",
        "postgresql://postgres:postgres@localhost:5432/file_ingestion",
    )

    # Local working directories (relative paths resolve under the service root).
    document_upload_dir: str = _env("DOCUMENT_UPLOAD_DIR", "data/uploads")
    document_output_dir: str = _env("DOCUMENT_OUTPUT_DIR", "data/output")
    max_upload_bytes: int = _env_int("MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
    max_pdf_pages: int = _env_int("MAX_PDF_PAGES", 20)

    # Whether to call the OpenRouter VLM to describe images (required for image
    # uploads; optional enrichment for PDF figures).
    document_describe_images: bool = _env_bool("DOCUMENT_DESCRIBE_IMAGES", True)
    openrouter_api_key: str = _env("OPENROUTER_API_KEY", "")
    # OpenRouter model identifier to use for VLM calls (set via .env)
    openrouter_model: str = _env("OPENROUTER_MODEL", "google/gemini-3.1-flash-lite")

    # OpenRouter embedding model (see https://openrouter.ai/models?output_modalities=embeddings).
    embedding_model: str = _env("EMBEDDING_MODEL", "openai/text-embedding-3-small")
    openrouter_embeddings_timeout_seconds: int = _env_int(
        "OPENROUTER_EMBEDDINGS_TIMEOUT_SECONDS", 60
    )
    embedding_batch_size: int = _env_int("EMBEDDING_BATCH_SIZE", 64)

    # HMAC secret + TTL bounds for signed file URLs.
    file_signing_secret: str = _env("FILE_SIGNING_SECRET", "change-me-in-production")
    file_signing_default_ttl_seconds: int = _env_int("FILE_SIGNING_DEFAULT_TTL_SECONDS", 300)
    file_signing_min_ttl_seconds: int = _env_int("FILE_SIGNING_MIN_TTL_SECONDS", 30)
    file_signing_max_ttl_seconds: int = _env_int("FILE_SIGNING_MAX_TTL_SECONDS", 900)


settings = Settings()
