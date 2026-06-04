"""Pydantic request/response models for the file-ingestion API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class FileUploadResponse(BaseModel):
    document_id: str
    file_name: str
    status: str
    source_type: str
    media_type: str


class FileDeleteResponse(BaseModel):
    document_id: str
    deleted: bool


class SignedImageUrl(BaseModel):
    filename: str
    url: str


class FileLinksResponse(BaseModel):
    document_id: str
    expires_at: str
    expires_in: int
    media_type: str
    source_url: str
    image_urls: List[SignedImageUrl] = []


class DocumentSummary(BaseModel):
    document_id: str
    file_name: str
    source_type: Optional[str] = None
    media_type: str
    chunk_count: int
    status: str
    ingestion_stage: Optional[str] = None
    completed_stages: List[str] = Field(default_factory=list)
    status_message: Optional[str] = None
    failure_code: Optional[str] = None
    failure_stage: Optional[str] = None
    failure_message: Optional[str] = None
    page_count: int = 0
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class DocumentListResponse(BaseModel):
    status: str
    document_count: int
    documents: List[DocumentSummary]


class DocumentResponse(BaseModel):
    status: str
    document: Dict[str, Any]


class ChunkResponse(BaseModel):
    status: str
    chunk: Dict[str, Any]


class ChunkListResponse(BaseModel):
    status: str
    document_id: str
    chunk_count: int
    chunks: List[Dict[str, Any]]


class MarkdownResponse(BaseModel):
    status: str
    document_id: str
    markdown: str


class ChunkEmbeddingResponse(BaseModel):
    status: str
    chunk_id: str
    document_id: str
    chunk_index: int
    embedding: Optional[List[float]] = None


class DocumentEmbeddingsResponse(BaseModel):
    status: str
    document_id: str
    embedding_count: int
    embeddings: List[Dict[str, Any]]


class IngestionProgress(BaseModel):
    current: Optional[int] = None
    total: Optional[int] = None
    unit: Optional[str] = None
    percent: Optional[int] = None


class IngestionStatusResponse(BaseModel):
    document_id: str
    status: str
    stage: Optional[str] = None
    completed_stages: List[str] = Field(default_factory=list)
    message: Optional[str] = None
    progress: IngestionProgress
    failure_code: Optional[str] = None
    failure_stage: Optional[str] = None
    failure_message: Optional[str] = None
    started_at: Optional[str] = None
    updated_at: Optional[str] = None
    completed_at: Optional[str] = None
