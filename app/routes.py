"""HTTP API for the standalone file-ingestion service.

Pipeline: upload -> convert (format-specific) -> chunk + embed (shared) ->
persist documents + chunks. No memory/MemBrain ingestion, no auth, no scoping.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, UploadFile, status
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
    PdfPageLimitError,
    UploadTooLargeError,
    chunk_converted_source,
    convert_source,
    delete_document_files,
    expected_document_paths,
    save_upload,
    validate_pdf_page_limit,
    resolve_storage_path,
)
from app.parsing import UnsupportedSourceError, resolve_converter
from app.schemas import (
    ChunkListResponse,
    ChunkResponse,
    ChunkEmbeddingResponse,
    DocumentEmbeddingsResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentSummary,
    FileDeleteResponse,
    FileLinksResponse,
    FileUploadResponse,
    IngestionStatusResponse,
    MarkdownResponse,
    SignedImageUrl,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

_IMAGE_FILE_RE = re.compile(r"^[A-Za-z0-9._-]+\.png$")


def _service_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _resolve_stored_path(value: str) -> Path:
    return resolve_storage_path(value)


def _iso_utc_from_unix(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()


def _internal_server_error(action: str, exc: Exception) -> HTTPException:
    logger.exception("Error while %s", action)
    return HTTPException(status_code=500, detail=f"Error while {action}: {exc}")


def _failure_details(stage: str) -> tuple[str, str]:
    by_stage = {
        "extracting_content": (
            "content_extraction_failed",
            "Content could not be extracted from the source file.",
        ),
        "describing_images": (
            "image_description_failed",
            "One or more document images could not be described.",
        ),
        "building_markdown": (
            "markdown_generation_failed",
            "Converted Markdown could not be generated.",
        ),
        "analyzing_content": (
            "content_analysis_failed",
            "The document could not be analyzed for semantic chunk boundaries.",
        ),
        "embedding_chunks": (
            "embedding_generation_failed",
            "Embeddings could not be generated for the document chunks.",
        ),
        "persisting_results": (
            "persistence_failed",
            "Processed document results could not be saved.",
        ),
    }
    return by_stage.get(
        stage,
        ("internal_error", "The document could not be ingested because of an internal error."),
    )


def _process_document(
    document_id: str,
    stored_source_path: Path,
    filename: str,
    mime: Optional[str],
) -> None:
    """Run ingestion after the upload response has been returned."""
    cleanup_paths = expected_document_paths(stored_source_path)
    active_stage = "extracting_content"

    def report_progress(
        stage: str,
        message: str,
        current: int | None,
        total: int | None,
        unit: str | None,
    ) -> None:
        nonlocal active_stage
        active_stage = stage
        storage.update_ingestion_progress(
            document_id,
            stage=stage,
            message=message,
            current=current,
            total=total,
            unit=unit,
        )

    try:
        if not storage.mark_document_processing(document_id):
            delete_document_files(cleanup_paths)
            return
        converted = convert_source(
            stored_source_path,
            filename=filename,
            mime=mime,
            progress_callback=report_progress,
        )
        parsed_document = chunk_converted_source(
            converted,
            source_path=stored_source_path,
            filename=Path(filename).name,
            progress_callback=report_progress,
        )
        parsed_chunks = parsed_document.get("chunks", [])
        if not parsed_chunks:
            raise DocumentIngestionError("No semantic chunks were produced from uploaded file")

        report_progress(
            "persisting_results",
            f"Saving document and {len(parsed_chunks)} chunks",
            None,
            None,
            None,
        )
        storage.upsert_document_with_chunks(
            document_id=document_id,
            file_name=parsed_document["file_name"],
            markdown=parsed_document["markdown"],
            source_path=parsed_document["source_path"],
            markdown_path=str(parsed_document["markdown_path"].relative_to(_service_root())),
            chunks_path=str(parsed_document["chunks_path"].relative_to(_service_root())),
            source_type=parsed_document["source_type"],
            media_type=parsed_document["media_type"],
            asset_dir=parsed_document.get("asset_dir"),
            source_metadata=parsed_document.get("source_metadata"),
            chunks=parsed_chunks,
        )
    except Exception as exc:
        logger.exception("Background ingestion failed for document %s", document_id)
        failed_stage = active_stage
        failure_code, failure_message = _failure_details(failed_stage)
        try:
            storage.update_ingestion_progress(
                document_id,
                stage="cleaning_up",
                message="Removing artifacts from failed ingestion",
                complete_previous_stage=False,
            )
        except Exception:
            logger.exception("Could not update cleanup stage for document %s", document_id)
        delete_document_files(cleanup_paths)
        try:
            storage.mark_document_failed(
                document_id,
                failure_code=failure_code,
                failure_stage=failed_stage,
                failure_message=failure_message,
            )
        except Exception:
            logger.exception("Could not mark document %s as failed", document_id)


@router.post(
    "/file/upload",
    response_model=FileUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    """Store a bounded upload and queue its ingestion in-process."""
    stored_source_path: Path | None = None
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="file must include a filename")
        try:
            converter = resolve_converter(file.filename, file.content_type)
        except UnsupportedSourceError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        doc_id, stored_source_path = await save_upload(file.filename, file)
        if converter.source_type == "pdf":
            await asyncio.to_thread(validate_pdf_page_limit, stored_source_path)

        media_type = converter.media_type(stored_source_path)
        await asyncio.to_thread(
            storage.create_queued_document,
            document_id=doc_id,
            file_name=Path(file.filename).name,
            source_path=str(stored_source_path.relative_to(_service_root())),
            source_type=converter.source_type,
            media_type=media_type,
        )
        background_tasks.add_task(
            _process_document,
            doc_id,
            stored_source_path,
            file.filename,
            file.content_type,
        )

        return FileUploadResponse(
            document_id=doc_id,
            file_name=Path(file.filename).name,
            status="queued",
            source_type=converter.source_type,
            media_type=media_type,
        )
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except PdfPageLimitError as exc:
        if stored_source_path is not None:
            await asyncio.to_thread(delete_document_files, expected_document_paths(stored_source_path))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DocumentIngestionError as exc:
        if stored_source_path is not None:
            await asyncio.to_thread(delete_document_files, expected_document_paths(stored_source_path))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as e:
        if stored_source_path is not None:
            await asyncio.to_thread(delete_document_files, expected_document_paths(stored_source_path))
        raise _internal_server_error("uploading file and persisting chunks", e)


@router.delete("/file/delete/{document_id}", response_model=FileDeleteResponse)
async def delete_file(document_id: str):
    """Delete a document, its chunks (cascade), and local assets."""
    try:
        paths = await asyncio.to_thread(storage.list_document_paths, document_id)
        if paths:
            try:
                source_path = _resolve_stored_path(paths[0])
                paths.extend(expected_document_paths(source_path))
            except DocumentIngestionError:
                logger.error("Stored source path is unsafe for document %s", document_id)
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
        document = await asyncio.to_thread(
            storage.get_document_record, document_id, include_paths=True
        )
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
        if not document.get("source_path"):
            raise HTTPException(status_code=409, detail="Document source is unavailable")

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

        document = await asyncio.to_thread(
            storage.get_document_record, document_id, include_paths=True
        )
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

        document = await asyncio.to_thread(
            storage.get_document_record, document_id, include_paths=True
        )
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


@router.get(
    "/documents/{document_id}/ingestion",
    response_model=IngestionStatusResponse,
)
async def get_document_ingestion_status(document_id: str):
    """Return the lightweight ingestion lifecycle snapshot used for polling."""
    try:
        ingestion = await asyncio.to_thread(storage.get_ingestion_status, document_id)
        if not ingestion:
            raise HTTPException(status_code=404, detail=f"Document {document_id} not found")
        return IngestionStatusResponse(**ingestion)
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"fetching ingestion status for document {document_id}", e)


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


@router.get("/documents/{document_id}/markdown", response_model=MarkdownResponse)
async def get_document_markdown(document_id: str):
    """Return converted Markdown separately from document metadata."""
    try:
        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail=f"Document {document_id} not found")
        if document.get("status") != "completed":
            raise HTTPException(
                status_code=409,
                detail=f"Document ingestion is {document.get('status')}",
            )
        markdown = await asyncio.to_thread(storage.get_document_markdown, document_id)
        if markdown is None:
            raise HTTPException(status_code=404, detail="Document Markdown not found")
        return MarkdownResponse(status="success", document_id=document_id, markdown=markdown)
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"fetching Markdown for document {document_id}", e)


@router.get(
    "/documents/{document_id}/embeddings",
    response_model=DocumentEmbeddingsResponse,
)
async def get_document_embeddings(document_id: str):
    """Return all chunk embeddings for a document."""
    try:
        document = await asyncio.to_thread(storage.get_document_record, document_id)
        if not document:
            raise HTTPException(status_code=404, detail=f"Document {document_id} not found")
        if document.get("status") != "completed":
            raise HTTPException(
                status_code=409,
                detail=f"Document ingestion is {document.get('status')}",
            )
        embeddings = await asyncio.to_thread(storage.get_document_embeddings, document_id)
        return DocumentEmbeddingsResponse(
            status="success",
            document_id=document_id,
            embedding_count=len(embeddings),
            embeddings=embeddings,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"fetching embeddings for document {document_id}", e)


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


@router.get("/chunks/{chunk_id}/embedding", response_model=ChunkEmbeddingResponse)
async def get_chunk_embedding(chunk_id: str):
    """Return one chunk's embedding separately from its text response."""
    try:
        chunk = await asyncio.to_thread(storage.get_chunk_embedding, chunk_id)
        if not chunk:
            raise HTTPException(status_code=404, detail=f"Chunk {chunk_id} not found")
        return ChunkEmbeddingResponse(
            status="success",
            chunk_id=chunk["chunk_id"],
            document_id=chunk["document_id"],
            chunk_index=chunk["chunk_index"],
            embedding=chunk.get("embedding"),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise _internal_server_error(f"fetching embedding for chunk {chunk_id}", e)
