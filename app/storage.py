"""PostgreSQL storage for parsed documents and semantic chunks.

Generic-only schema (no legacy ``pdf_path``/``images_dir`` aliases) and no
user/organization scoping — this service only stores documents and chunks. The
``memories`` table and all MemBrain ingestion are intentionally absent.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from pgvector.sqlalchemy import Vector

from app.db import Base, SessionLocal, engine

logger = logging.getLogger(__name__)

_TRACKED_INGESTION_STAGES = {
    "extracting_content",
    "describing_images",
    "building_markdown",
    "analyzing_content",
    "embedding_chunks",
    "persisting_results",
    "cleaning_up",
}


class DocumentModel(Base):
    """SQLAlchemy model for parsed documents (generic, multi-format)."""

    __tablename__ = "documents"

    id = Column(String, primary_key=True)
    file_name = Column(String, nullable=False)
    markdown = Column(Text, nullable=True)
    source_path = Column(Text, nullable=True)
    markdown_path = Column(Text, nullable=True)
    chunks_path = Column(Text, nullable=True)
    source_type = Column(String(64), nullable=True)
    media_type = Column(String(128), nullable=True)
    asset_dir = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="queued", index=True)
    ingestion_stage = Column(String(64), nullable=True)
    completed_stages = Column(JSONB, nullable=False, default=list)
    progress_current = Column(Integer, nullable=True)
    progress_total = Column(Integer, nullable=True)
    progress_unit = Column(String(32), nullable=True)
    status_message = Column(Text, nullable=True)
    failure_code = Column(String(64), nullable=True)
    failure_stage = Column(String(64), nullable=True)
    failure_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    # Folds page_count/unreadable_pages plus per-format extras (width/height...).
    source_metadata = Column(JSONB, nullable=True, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_documents_file", "file_name"),
    )


class ChunkModel(Base):
    """SQLAlchemy model for parsed semantic chunks."""

    __tablename__ = "chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(String, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    page_start = Column(Integer, nullable=False, default=0)
    page_end = Column(Integer, nullable=False, default=0)
    element_start = Column(Integer, nullable=False, default=0)
    element_end = Column(Integer, nullable=False, default=0)
    char_start = Column(Integer, nullable=False, default=0)
    char_end = Column(Integer, nullable=False, default=0)
    bboxes = Column(JSONB, nullable=False, default=list)
    embedding = Column(Vector(), nullable=True)

    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_chunks_document_chunk_index"),
        Index("idx_chunks_document", "document_id"),
    )


def init_db() -> None:
    """Create tables idempotently. Safe to call on startup every time."""
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    Base.metadata.create_all(engine)
    logger.info("Initialized database schema")


def create_queued_document(
    *,
    document_id: str,
    file_name: str,
    source_path: str,
    source_type: Optional[str],
    media_type: Optional[str],
) -> None:
    session = SessionLocal()
    try:
        session.add(
            DocumentModel(
                id=document_id,
                file_name=file_name,
                source_path=source_path,
                source_type=source_type,
                media_type=media_type,
                status="queued",
                ingestion_stage="queued",
                completed_stages=[],
                status_message="Upload accepted and queued for ingestion",
                source_metadata={},
            )
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def mark_document_processing(document_id: str) -> bool:
    return _update_document_status(
        document_id,
        status="processing",
        ingestion_stage="extracting_content",
        status_message="Extracting content from source",
        progress_current=None,
        progress_total=None,
        progress_unit=None,
        failure_code=None,
        failure_stage=None,
        failure_message=None,
        started_at=datetime.utcnow(),
        completed_at=None,
    )


def update_ingestion_progress(
    document_id: str,
    *,
    stage: str,
    message: str,
    current: Optional[int] = None,
    total: Optional[int] = None,
    unit: Optional[str] = None,
    complete_previous_stage: bool = True,
) -> bool:
    return _update_document_status(
        document_id,
        status="processing",
        ingestion_stage=stage,
        status_message=message,
        progress_current=current,
        progress_total=total,
        progress_unit=unit,
        _complete_previous_stage=complete_previous_stage,
    )


def mark_document_failed(
    document_id: str,
    *,
    failure_code: str,
    failure_stage: str,
    failure_message: str,
) -> None:
    _update_document_status(
        document_id,
        status="failed",
        ingestion_stage=failure_stage,
        status_message="Ingestion failed; generated artifacts were cleaned up",
        progress_current=None,
        progress_total=None,
        progress_unit=None,
        failure_code=failure_code,
        failure_stage=failure_stage,
        failure_message=failure_message,
        completed_at=datetime.utcnow(),
        source_path=None,
        markdown_path=None,
        chunks_path=None,
        asset_dir=None,
    )


def _update_document_status(document_id: str, *, status: str, **values: Any) -> bool:
    session = SessionLocal()
    try:
        row = session.get(DocumentModel, document_id)
        if row is None:
            return False
        row.status = status
        row.updated_at = datetime.utcnow()
        complete_previous_stage = bool(values.pop("_complete_previous_stage", True))
        next_stage = values.get("ingestion_stage")
        if (
            complete_previous_stage
            and next_stage
            and next_stage != row.ingestion_stage
            and row.ingestion_stage in _TRACKED_INGESTION_STAGES
        ):
            completed = list(row.completed_stages or [])
            if row.ingestion_stage not in completed:
                completed.append(row.ingestion_stage)
            row.completed_stages = completed
        for key, value in values.items():
            setattr(row, key, value)
        session.commit()
        return True
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def upsert_document_with_chunks(
    *,
    document_id: str,
    file_name: str,
    markdown: str,
    source_path: str,
    markdown_path: str,
    chunks_path: str,
    source_type: Optional[str],
    media_type: Optional[str],
    asset_dir: Optional[str],
    source_metadata: Optional[Dict[str, Any]],
    chunks: List[Dict[str, Any]],
) -> None:
    """Insert or replace a document and its chunks in one transaction."""
    session = SessionLocal()
    try:
        existing = session.get(DocumentModel, document_id)
        if existing is not None:
            existing.file_name = file_name
            existing.markdown = markdown
            existing.source_path = source_path
            existing.markdown_path = markdown_path
            existing.chunks_path = chunks_path
            existing.source_type = source_type
            existing.media_type = media_type
            existing.asset_dir = asset_dir
            existing.source_metadata = source_metadata or {}
            existing.status = "completed"
            completed = list(existing.completed_stages or [])
            if existing.ingestion_stage in _TRACKED_INGESTION_STAGES:
                if existing.ingestion_stage not in completed:
                    completed.append(existing.ingestion_stage)
            existing.completed_stages = completed
            existing.ingestion_stage = "completed"
            existing.status_message = "Ingestion completed successfully"
            existing.progress_current = None
            existing.progress_total = None
            existing.progress_unit = None
            existing.failure_code = None
            existing.failure_stage = None
            existing.failure_message = None
            existing.completed_at = datetime.utcnow()
            existing.updated_at = datetime.utcnow()
            # Replace chunks wholesale.
            session.query(ChunkModel).filter(ChunkModel.document_id == document_id).delete()
        else:
            raise RuntimeError(f"Document {document_id} was deleted during ingestion")

        # Ensure the parent document row exists before inserting chunks.
        # There is no ORM relationship() linking the models, so SQLAlchemy's
        # unit of work cannot guarantee the document INSERT is ordered ahead of
        # the chunk INSERTs; flush explicitly to enforce it.
        session.flush()

        for chunk in chunks:
            location = chunk.get("location", {}) or {}
            page_range = location.get("page_range", [0, 0]) or [0, 0]
            element_range = location.get("element_range", [0, 0]) or [0, 0]
            char_range = location.get("char_range", [0, 0]) or [0, 0]
            session.add(
                ChunkModel(
                    id=uuid.uuid4(),
                    document_id=document_id,
                    chunk_index=int(chunk.get("index", 0)),
                    text=str(chunk.get("text", "")),
                    page_start=int(page_range[0]),
                    page_end=int(page_range[1]),
                    element_start=int(element_range[0]),
                    element_end=int(element_range[1]),
                    char_start=int(char_range[0]),
                    char_end=int(char_range[1]),
                    bboxes=location.get("bboxes", []) or [],
                    embedding=chunk.get("embedding"),
                )
            )
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def fetch_document_chunks(document_id: str, *, include_embedding: bool = False) -> List[Dict[str, Any]]:
    """Return persisted chunks for a document, ordered by chunk_index."""
    session = SessionLocal()
    try:
        rows = (
            session.query(ChunkModel)
            .filter(ChunkModel.document_id == document_id)
            .order_by(ChunkModel.chunk_index.asc())
            .all()
        )
        return [_chunk_to_dict(row, include_embedding=include_embedding) for row in rows]
    finally:
        session.close()


def list_document_summaries() -> List[Dict[str, Any]]:
    """Return all documents (newest first) with chunk counts, without full markdown."""
    session = SessionLocal()
    try:
        rows = (
            session.query(
                DocumentModel,
                func.count(ChunkModel.id).label("chunk_count"),
            )
            .outerjoin(ChunkModel, ChunkModel.document_id == DocumentModel.id)
            .group_by(DocumentModel.id)
            .order_by(DocumentModel.created_at.desc())
            .all()
        )
        return [_document_summary_to_dict(doc, int(chunk_count or 0)) for doc, chunk_count in rows]
    finally:
        session.close()


def get_document_record(document_id: str, *, include_paths: bool = False) -> Optional[Dict[str, Any]]:
    """Return a single document row as a dict, or None."""
    session = SessionLocal()
    try:
        row = session.get(DocumentModel, document_id)
        if row is None:
            return None
        return _document_to_dict(row, include_paths=include_paths)
    finally:
        session.close()


def get_chunk_record(chunk_id: str, *, include_embedding: bool = False) -> Optional[Dict[str, Any]]:
    """Return a single chunk row as a dict, or None."""
    session = SessionLocal()
    try:
        try:
            key = uuid.UUID(str(chunk_id))
        except ValueError:
            return None
        row = session.get(ChunkModel, key)
        if row is None:
            return None
        return _chunk_to_dict(row, include_embedding=include_embedding)
    finally:
        session.close()


def list_document_paths(document_id: str) -> List[str]:
    """Return on-disk paths (source + asset dir) referenced by a document."""
    session = SessionLocal()
    try:
        row = session.get(DocumentModel, document_id)
        if row is None:
            return []
        paths: List[str] = []
        for value in (row.source_path, row.markdown_path, row.chunks_path, row.asset_dir):
            if value:
                paths.append(str(value))
        return paths
    finally:
        session.close()


def delete_document_record(document_id: str) -> bool:
    """Delete a document row (chunks cascade). Returns True if a row existed."""
    session = SessionLocal()
    try:
        row = session.get(DocumentModel, document_id)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _document_summary_to_dict(row: DocumentModel, chunk_count: int) -> Dict[str, Any]:
    metadata = row.source_metadata or {}
    return {
        "document_id": row.id,
        "file_name": row.file_name,
        "source_type": row.source_type,
        "media_type": row.media_type or "application/octet-stream",
        "chunk_count": chunk_count,
        "status": row.status,
        "ingestion_stage": row.ingestion_stage,
        "completed_stages": list(row.completed_stages or []),
        "status_message": row.status_message,
        "failure_code": row.failure_code,
        "failure_stage": row.failure_stage,
        "failure_message": row.failure_message,
        "page_count": int(metadata.get("page_count", 0) or 0),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _document_to_dict(row: DocumentModel, *, include_paths: bool = False) -> Dict[str, Any]:
    metadata = row.source_metadata or {}
    result = {
        "document_id": row.id,
        "file_name": row.file_name,
        "source_type": row.source_type,
        "media_type": row.media_type or "application/octet-stream",
        "source_metadata": metadata,
        "status": row.status,
        "ingestion_stage": row.ingestion_stage,
        "completed_stages": list(row.completed_stages or []),
        "status_message": row.status_message,
        "failure_code": row.failure_code,
        "failure_stage": row.failure_stage,
        "failure_message": row.failure_message,
        "page_count": int(metadata.get("page_count", 0) or 0),
        "unreadable_pages": list(metadata.get("unreadable_pages", []) or []),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if include_paths:
        result.update(
            {
                "source_path": row.source_path,
                "markdown_path": row.markdown_path,
                "chunks_path": row.chunks_path,
                "asset_dir": row.asset_dir,
            }
        )
    return result


def get_ingestion_status(document_id: str) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        row = session.get(DocumentModel, document_id)
        if row is None:
            return None
        percent: Optional[int] = None
        if row.progress_total and row.progress_current is not None:
            percent = min(100, round((row.progress_current / row.progress_total) * 100))
        return {
            "document_id": row.id,
            "status": row.status,
            "stage": row.ingestion_stage,
            "completed_stages": list(row.completed_stages or []),
            "message": row.status_message,
            "progress": {
                "current": row.progress_current,
                "total": row.progress_total,
                "unit": row.progress_unit,
                "percent": percent,
            },
            "failure_code": row.failure_code,
            "failure_stage": row.failure_stage,
            "failure_message": row.failure_message,
            "started_at": row.started_at.isoformat() if row.started_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        }
    finally:
        session.close()


def _chunk_to_dict(row: ChunkModel, *, include_embedding: bool = False) -> Dict[str, Any]:
    result = {
        "chunk_id": str(row.id),
        "document_id": row.document_id,
        "chunk_index": row.chunk_index,
        "index": row.chunk_index,
        "text": row.text,
        "location": {
            "page_range": [row.page_start, row.page_end],
            "element_range": [row.element_start, row.element_end],
            "char_range": [row.char_start, row.char_end],
            "bboxes": row.bboxes or [],
        },
    }
    if include_embedding:
        result["embedding"] = (
            [float(value) for value in row.embedding]
            if row.embedding is not None
            else None
        )
    return result


def get_document_markdown(document_id: str) -> Optional[str]:
    session = SessionLocal()
    try:
        row = session.get(DocumentModel, document_id)
        return row.markdown if row is not None else None
    finally:
        session.close()


def get_chunk_embedding(chunk_id: str) -> Optional[Dict[str, Any]]:
    return get_chunk_record(chunk_id, include_embedding=True)


def get_document_embeddings(document_id: str) -> List[Dict[str, Any]]:
    chunks = fetch_document_chunks(document_id, include_embedding=True)
    return [
        {
            "chunk_id": chunk["chunk_id"],
            "chunk_index": chunk["chunk_index"],
            "embedding": chunk.get("embedding"),
        }
        for chunk in chunks
    ]
