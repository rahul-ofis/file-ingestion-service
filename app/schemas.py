"""Pydantic request/response models for the file-ingestion API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class FileUploadResponse(BaseModel):
    document_id: str
    file_name: str
    chunk_count: int
    chunk_ids: List[str]
    source_path: str
    source_type: str
    media_type: str
    asset_dir: Optional[str] = None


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
