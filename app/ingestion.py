"""Document ingestion helpers for the file upload/delete endpoints.

The pipeline is split into two stages:

  1. ``convert_source`` — format-specific: resolve a converter via the registry
     and turn the uploaded source into Markdown (+ rich elements for PDFs).
  2. ``chunk_converted_source`` — shared: turn Markdown/elements into embedded
     semantic chunks, identical for every format.

This service ends at persisting documents + chunks; there is no memory ingest.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from app.config import settings
from app.parsing import (
    ConvertedSource,
    SemanticChunker,
    parse_markdown_to_elements,
    resolve_converter,
)

logger = logging.getLogger(__name__)


class DocumentIngestionError(RuntimeError):
    """Raised when parsing or ingestion fails."""


def _service_root() -> Path:
    # app/ -> file-ingestion-service/
    return Path(__file__).resolve().parents[1]


def _resolve_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return (_service_root() / path).resolve()


def _relative_to_service(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(_service_root()))
    except ValueError:
        return str(resolved)


def save_upload(file_name: str, file_bytes: bytes, document_id: Optional[str] = None) -> tuple[str, Path]:
    """Persist an uploaded source file to local disk and return (id, abs path)."""
    doc_id = document_id or str(uuid4())
    upload_dir = _resolve_path(settings.document_upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    safe_name = Path(file_name).name
    final_name = f"{doc_id}_{safe_name}"
    target_path = upload_dir / final_name
    target_path.write_bytes(file_bytes)
    return doc_id, target_path


def convert_source(source_path: Path, *, filename: str, mime: Optional[str] = None) -> ConvertedSource:
    """Stage 1 (format-specific): resolve a converter and produce Markdown.

    Raises:
        parsing.UnsupportedSourceError: the file type has no registered converter
            (the caller maps this to an HTTP 400).
    """
    output_dir = _resolve_path(settings.document_output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    converter = resolve_converter(filename, mime)
    return converter.convert(
        source_path,
        output_dir,
        describe_images=settings.document_describe_images,
    )


def chunk_converted_source(
    converted: ConvertedSource,
    *,
    source_path: Path,
    filename: str,
) -> Dict[str, Any]:
    """Stage 2 (shared): turn a converted source into persisted chunk payloads.

    Uses rich elements when the converter supplied them (PDF); otherwise derives
    elements from the Markdown so layout-less formats flow through the same
    chunker. Returns the dict shape the upload route consumes.
    """
    output_dir = _resolve_path(settings.document_output_dir)
    chunks_dir = output_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    stem = converted.markdown_path.stem
    output_chunks_path = chunks_dir / f"{stem}.json"

    elements = converted.elements
    if not elements:
        elements = parse_markdown_to_elements(converted.markdown)

    page_count = int(converted.source_metadata.get("page_count", 0) or 0)
    chunks = SemanticChunker().chunk(
        elements,
        filename=filename,
        stem=stem,
        page_count=page_count,
    )
    # JSON dump omits embeddings (large); the DB payload keeps them.
    chunk_dicts = [chunk.to_dict() for chunk in chunks]
    output_chunks_path.write_text(json.dumps(chunk_dicts, indent=2), encoding="utf-8")

    chunk_payloads = []
    for chunk in chunks:
        payload = chunk.to_dict()
        payload["embedding"] = chunk.embedding
        chunk_payloads.append(payload)

    asset_dir = converted.asset_dir
    rel_asset = _relative_to_service(asset_dir) if asset_dir else None

    return {
        "file_name": filename,
        "markdown_path": converted.markdown_path,
        "markdown": converted.markdown,
        "chunks_path": output_chunks_path,
        "source_type": converted.source_type,
        "media_type": converted.media_type,
        "source_metadata": dict(converted.source_metadata),
        "source_path": _relative_to_service(source_path),
        "asset_dir": rel_asset,
        "page_count": page_count,
        "unreadable_pages": list(converted.source_metadata.get("unreadable_pages", []) or []),
        "chunks": chunk_payloads,
    }


def delete_document_files(paths: List[str]) -> None:
    """Delete known document assets referenced by stored paths."""
    root = _service_root()
    for stored in paths:
        if not stored:
            continue
        candidate = Path(stored)
        if not candidate.is_absolute():
            candidate = (root / candidate).resolve()
        else:
            candidate = candidate.resolve()
        try:
            if candidate.is_dir():
                shutil.rmtree(candidate, ignore_errors=True)
            elif candidate.exists():
                candidate.unlink(missing_ok=True)
        except Exception:
            logger.warning("Failed to remove document asset: %s", candidate, exc_info=True)
