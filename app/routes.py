"""HTTP API for the standalone file-ingestion service.

Pipeline: upload -> convert (format-specific) -> chunk + embed (shared) ->
persist documents + chunks. No memory/MemBrain ingestion, no auth, no scoping.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi import Request as FastAPIRequest
from fastapi.responses import FileResponse

from app import storage
from app.config import settings
from app.file_signing import (
    build_image_signed_path,
    build_source_signed_path,
    compute_signature,
    verify_signature,
)
from app.ingestion import (
    DocumentIngestionError,
    chunk_converted_source,
    convert_source,
    delete_document_files,
    save_upload,
)
from app.parsing import UnsupportedSourceError
from app.parsing.converters import (
    ImageConversionError,
    ImageDecodeError,
    MarkdownSourceError,
)
from app.schemas import (
    ChunkListResponse,
    ChunkResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentSummary,
    FileDeleteResponse,
    FileLinksResponse,
    FileUploadResponse,
    SignedImageUrl,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

_IMAGE_FILE_RE = re.compile(r"^[A-Za-z0-9._-]+\.png$")


def _service_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _resolve_stored_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path.resolve()
    return (_service_root() / path).resolve()


def _iso_utc_from_unix(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()


def _internal_server_error(action: str, exc: Exception) -> HTTPException:
    logger.exception("Error while %s", action)
    return HTTPException(status_code=500, detail=f"Error while {action}: {exc}")


@router.post("/file/upload", response_model=FileUploadResponse)
async def upload_file(
    file: UploadFile = File(...),
):
    """Upload a source file, parse semantic chunks, and persist them.

    Supported formats are resolved via the converter registry (PDF, image,
    Markdown). The pipeline runs in two stages: a format-specific converter
    (source -> Markdown) then the shared chunker (Markdown/elements -> chunks).
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="file must include a filename")

        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")

        doc_id, stored_source_path = await asyncio.to_thread(save_upload, file.filename, file_bytes)
        try:
            converted = await asyncio.to_thread(
                convert_source,
                stored_source_path,
                filename=file.filename,
                mime=file.content_type,
            )
        except (UnsupportedSourceError, MarkdownSourceError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ImageDecodeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ImageConversionError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        parsed_document = await asyncio.to_thread(
            chunk_converted_source,
            converted,
            source_path=stored_source_path,
            filename=Path(file.filename).name,
        )
        parsed_chunks = parsed_document.get("chunks", [])
        if len(parsed_chunks) == 0:
            raise HTTPException(status_code=400, detail="No semantic chunks were produced from uploaded file")

        await asyncio.to_thread(
            storage.upsert_document_with_chunks,
            document_id=doc_id,
            file_name=parsed_document["file_name"],
            markdown=parsed_document["markdown"],
            source_path=parsed_document["source_path"],
            source_type=parsed_document["source_type"],
            media_type=parsed_document["media_type"],
            asset_dir=parsed_document.get("asset_dir"),
            source_metadata=parsed_document.get("source_metadata"),
            chunks=parsed_chunks,
        )

        persisted = await asyncio.to_thread(storage.fetch_document_chunks, doc_id)
        if not persisted:
            raise HTTPException(status_code=500, detail="Document chunks were not persisted")

        return FileUploadResponse(
            document_id=doc_id,
            file_name=parsed_document["file_name"],
            chunk_count=len(persisted),
            chunk_ids=[str(chunk["chunk_id"]) for chunk in persisted],
            source_path=parsed_document["source_path"],
            source_type=parsed_document["source_type"],
            media_type=parsed_document["media_type"],
            asset_dir=parsed_document.get("asset_dir"),
        )
    except HTTPException:
        raise
    except DocumentIngestionError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    except Exception as e:
        raise _internal_server_error("uploading file and persisting chunks", e)


@router.delete("/file/delete/{document_id}", response_model=FileDeleteResponse)
async def delete_file(document_id: str):
    """Delete a document, its chunks (cascade), and local assets."""
    try:
        paths = await asyncio.to_thread(storage.list_document_paths, document_id)
        deleted = await asyncio.to_thread(storage.delete_document_record, document_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Document not found")
        await asyncio.to_thread(delete_document_files, paths)
        return FileDeleteResponse(document_id=document_id, deleted=True)
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error("deleting document", e)


@router.get("/file/{document_id}/links", response_model=FileLinksResponse)
async def issue_file_links(
    document_id: str,
    ttl: int = Query(
        settings.file_signing_default_ttl_seconds,
        ge=settings.file_signing_min_ttl_seconds,
        le=settings.file_signing_max_ttl_seconds,
    ),
):
    """Issue short-lived signed URLs for the document source and extracted images."""
    try:
        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        expires_in = int(ttl)
        exp = int(time.time()) + expires_in
        media_type = str(document.get("media_type") or "application/octet-stream")

        def _sign(path: str, filename: str = "") -> str:
            return compute_signature(
                secret=settings.file_signing_secret,
                method="GET",
                path=path,
                exp=exp,
                document_id=document_id,
                filename=filename,
            )

        source_url = build_source_signed_path(
            document_id=document_id,
            exp=exp,
            sig=_sign(f"/api/v1/files/{document_id}/source"),
        )

        image_urls: List[SignedImageUrl] = []
        raw_asset_dir = str(document.get("asset_dir") or "").strip()
        if raw_asset_dir:
            asset_dir = _resolve_stored_path(raw_asset_dir)
            if asset_dir.exists() and asset_dir.is_dir():
                for image_path in sorted(asset_dir.glob("*.png")):
                    filename = image_path.name
                    endpoint = f"/api/v1/files/{document_id}/images/{filename}"
                    image_urls.append(
                        SignedImageUrl(
                            filename=filename,
                            url=build_image_signed_path(
                                document_id=document_id,
                                filename=filename,
                                exp=exp,
                                sig=_sign(endpoint, filename),
                            ),
                        )
                    )

        return FileLinksResponse(
            document_id=document_id,
            expires_at=_iso_utc_from_unix(exp),
            expires_in=expires_in,
            media_type=media_type,
            source_url=source_url,
            image_urls=image_urls,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"issuing signed links for document {document_id}", e)


@router.get("/files/{document_id}/source")
async def stream_document_source(
    document_id: str,
    request: FastAPIRequest,
    exp: int = Query(...),
    sig: str = Query(...),
):
    """Stream the document source asset (any format) via a signed URL."""
    try:
        verify_result = verify_signature(
            secret=settings.file_signing_secret,
            method="GET",
            path=request.url.path,
            exp=exp,
            document_id=document_id,
            filename="",
            sig=sig,
        )
        if verify_result == "expired":
            raise HTTPException(status_code=403, detail={"error": "link_expired"})
        if verify_result != "ok":
            raise HTTPException(status_code=403, detail={"error": "invalid_signature"})

        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        raw_path = str(document.get("source_path") or "")
        media_type = str(document.get("media_type") or "application/octet-stream")

        source_path = _resolve_stored_path(raw_path)
        upload_root = (_service_root() / settings.document_upload_dir).resolve()
        if upload_root not in source_path.parents:
            raise HTTPException(status_code=403, detail={"error": "forbidden_path"})
        if not source_path.exists() or not source_path.is_file():
            raise HTTPException(status_code=404, detail="Source file not found")

        file_name = str(document.get("file_name") or source_path.name)
        return FileResponse(
            path=str(source_path),
            media_type=media_type,
            filename=file_name,
            content_disposition_type="inline",
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"streaming document source for {document_id}", e)


@router.get("/files/{document_id}/images/{filename}")
async def stream_document_image(
    document_id: str,
    filename: str,
    request: FastAPIRequest,
    exp: int = Query(...),
    sig: str = Query(...),
):
    """Stream an extracted PNG image by validating the signed URL."""
    try:
        if not _IMAGE_FILE_RE.fullmatch(filename):
            raise HTTPException(status_code=400, detail="Invalid image filename")

        verify_result = verify_signature(
            secret=settings.file_signing_secret,
            method="GET",
            path=request.url.path,
            exp=exp,
            document_id=document_id,
            filename=filename,
            sig=sig,
        )
        if verify_result == "expired":
            raise HTTPException(status_code=403, detail={"error": "link_expired"})
        if verify_result != "ok":
            raise HTTPException(status_code=403, detail={"error": "invalid_signature"})

        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")

        raw_asset_dir = str(document.get("asset_dir") or "").strip()
        if not raw_asset_dir:
            raise HTTPException(status_code=404, detail="Image not found")

        asset_dir = _resolve_stored_path(raw_asset_dir)
        if not asset_dir.exists() or not asset_dir.is_dir():
            raise HTTPException(status_code=404, detail="Image not found")

        image_path = (asset_dir / filename).resolve()
        if image_path.parent != asset_dir.resolve():
            raise HTTPException(status_code=403, detail={"error": "forbidden_path"})
        if not image_path.exists() or not image_path.is_file():
            raise HTTPException(status_code=404, detail="Image not found")

        return FileResponse(path=str(image_path), media_type="image/png")
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(
            f"streaming document image {filename} for {document_id}", e
        )


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents():
    """Return all persisted documents (newest first), without full markdown."""
    try:
        rows = await asyncio.to_thread(storage.list_document_summaries)
        documents = [DocumentSummary(**row) for row in rows]
        return DocumentListResponse(
            status="success",
            document_count=len(documents),
            documents=documents,
        )
    except Exception as e:
        raise _internal_server_error("listing documents", e)


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document_by_id(document_id: str):
    """Fetch a persisted document record by document_id."""
    try:
        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail=f"Document {document_id} not found")
        return DocumentResponse(status="success", document=document)
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"fetching document {document_id}", e)


@router.get("/documents/{document_id}/chunks", response_model=ChunkListResponse)
async def list_document_chunks(document_id: str):
    """Return all chunks for a document, ordered by chunk_index."""
    try:
        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail=f"Document {document_id} not found")
        chunks = await asyncio.to_thread(storage.fetch_document_chunks, document_id)
        return ChunkListResponse(
            status="success",
            document_id=document_id,
            chunk_count=len(chunks),
            chunks=chunks,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"listing chunks for document {document_id}", e)


@router.get("/chunks/{chunk_id}", response_model=ChunkResponse)
async def get_chunk_by_id(chunk_id: str):
    """Fetch a persisted chunk record by chunk_id."""
    try:
        chunk = await asyncio.to_thread(storage.get_chunk_record, chunk_id)
        if not chunk:
            raise HTTPException(status_code=404, detail=f"Chunk {chunk_id} not found")
        return ChunkResponse(status="success", chunk=chunk)
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"fetching chunk {chunk_id}", e)
