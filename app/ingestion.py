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

import fitz
from fastapi import UploadFile

from app.config import settings
from app.parsing import (
    ConvertedSource,
    ProgressCallback,
    SemanticChunker,
    parse_markdown_to_elements,
    resolve_converter,
)

logger = logging.getLogger(__name__)


class DocumentIngestionError(RuntimeError):
    """Raised when parsing or ingestion fails."""


class UploadTooLargeError(DocumentIngestionError):
    """Raised when an upload exceeds the configured byte limit."""


class PdfPageLimitError(DocumentIngestionError):
    """Raised when a PDF exceeds the configured page limit."""


class UnsafeStoragePathError(DocumentIngestionError):
    """Raised when a stored path escapes configured storage roots."""


def _service_root() -> Path:
    # app/ -> file-ingestion-service/
    return Path(__file__).resolve().parents[1]


def _configured_storage_roots() -> list[Path]:
    service_root = _service_root()
    roots: list[Path] = []
    for value in (settings.document_upload_dir, settings.document_output_dir):
        path = Path(value)
        if path.is_absolute():
            raise UnsafeStoragePathError("Configured storage roots must be relative")
        resolved = (service_root / path).resolve()
        if resolved != service_root and service_root not in resolved.parents:
            raise UnsafeStoragePathError(
                f"Configured storage root escapes the service root: {value}"
            )
        roots.append(resolved)
    return roots


def resolve_storage_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        raise UnsafeStoragePathError("Storage paths must be relative to the service root")
    resolved = (_service_root() / path).resolve()
    allowed_roots = _configured_storage_roots()
    if not any(resolved == root or root in resolved.parents for root in allowed_roots):
        raise UnsafeStoragePathError(f"Storage path escapes configured roots: {value}")
    return resolved


def _relative_to_service(path: Path) -> str:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(_service_root())
    except ValueError as exc:
        raise UnsafeStoragePathError(f"Path escapes the service root: {path}") from exc
    resolve_storage_path(str(relative))
    return str(relative)


async def save_upload(
    file_name: str,
    upload: UploadFile,
    document_id: Optional[str] = None,
) -> tuple[str, Path]:
    """Stream an upload to disk while enforcing the configured byte limit."""
    doc_id = document_id or str(uuid4())
    upload_dir = resolve_storage_path(settings.document_upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    safe_name = Path(file_name).name
    final_name = f"{doc_id}_{safe_name}"
    target_path = upload_dir / final_name
    total = 0
    try:
        with target_path.open("wb") as destination:
            while chunk := await upload.read(1024 * 1024):
                total += len(chunk)
                if total > settings.max_upload_bytes:
                    raise UploadTooLargeError(
                        f"Upload exceeds the {settings.max_upload_bytes // (1024 * 1024)} MiB limit"
                    )
                destination.write(chunk)
    except Exception:
        target_path.unlink(missing_ok=True)
        raise
    if total == 0:
        target_path.unlink(missing_ok=True)
        raise DocumentIngestionError("Uploaded file is empty")
    return doc_id, target_path


def validate_pdf_page_limit(source_path: Path) -> None:
    """Reject PDFs exceeding the configured page limit before queueing work."""
    try:
        with fitz.open(source_path) as document:
            page_count = document.page_count
    except Exception as exc:
        raise DocumentIngestionError(f"Could not open PDF: {exc}") from exc
    if page_count > settings.max_pdf_pages:
        raise PdfPageLimitError(
            f"PDF has {page_count} pages; the maximum is {settings.max_pdf_pages}"
        )


def convert_source(
    source_path: Path,
    *,
    filename: str,
    mime: Optional[str] = None,
    progress_callback: ProgressCallback | None = None,
) -> ConvertedSource:
    """Stage 1 (format-specific): resolve a converter and produce Markdown.

    Raises:
        parsing.UnsupportedSourceError: the file type has no registered converter
            (the caller maps this to an HTTP 400).
    """
    output_dir = resolve_storage_path(settings.document_output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    converter = resolve_converter(filename, mime)
    return converter.convert(
        source_path,
        output_dir,
        describe_images=settings.document_describe_images,
        progress_callback=progress_callback,
    )


def chunk_converted_source(
    converted: ConvertedSource,
    *,
    source_path: Path,
    filename: str,
    progress_callback: ProgressCallback | None = None,
) -> Dict[str, Any]:
    """Stage 2 (shared): turn a converted source into persisted chunk payloads.

    Uses rich elements when the converter supplied them (PDF); otherwise derives
    elements from the Markdown so layout-less formats flow through the same
    chunker. Returns the dict shape the upload route consumes.
    """
    output_dir = resolve_storage_path(settings.document_output_dir)
    chunks_dir = output_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    stem = converted.markdown_path.stem
    output_chunks_path = chunks_dir / f"{stem}.json"

    elements = converted.elements
    if not elements:
        elements = parse_markdown_to_elements(converted.markdown)

    page_count = int(converted.source_metadata.get("page_count", 0) or 0)
    chunks = SemanticChunker(progress_callback=progress_callback).chunk(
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


def expected_document_paths(source_path: Path) -> List[str]:
    """Return all artifact locations that may be produced for a saved source."""
    safe_stem = "".join(
        char if char.isalnum() or char in {"-", "_"} else "_"
        for char in source_path.stem
    ).strip("_") or "document"
    output_dir = resolve_storage_path(settings.document_output_dir)
    return [
        _relative_to_service(source_path),
        _relative_to_service(output_dir / "content" / f"{safe_stem}.md"),
        _relative_to_service(output_dir / "chunks" / f"{safe_stem}.json"),
        _relative_to_service(output_dir / "images" / safe_stem),
    ]


def delete_document_files(paths: List[str]) -> None:
    """Delete document artifacts only when they are inside configured roots."""
    for stored in paths:
        if not stored:
            continue
        try:
            candidate = resolve_storage_path(stored)
            if candidate.is_dir():
                shutil.rmtree(candidate, ignore_errors=True)
            elif candidate.exists():
                candidate.unlink(missing_ok=True)
        except UnsafeStoragePathError:
            logger.error("Refusing to delete unsafe document path: %s", stored)
        except Exception:
            logger.warning("Failed to remove document asset: %s", stored, exc_info=True)
