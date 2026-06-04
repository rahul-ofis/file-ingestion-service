import type {
  ApiError,
  ChunkListResponse,
  ChunkEmbeddingResponse,
  ChunkResponse,
  DocumentListResponse,
  DocumentResponse,
  FileLinksResponse,
  FileUploadResponse,
  HealthResponse,
  MarkdownResponse,
  DocumentEmbeddingsResponse,
  IngestionStatusResponse,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ||
  "http://localhost:8000";

export function absoluteApiUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE}${normalized}`;
}

function formatDetail(detail: ApiError["detail"]): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "error" in detail) {
    return String(detail.error);
  }
  return JSON.stringify(detail);
}

async function parseError(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as ApiError;
    if (body.detail) return formatDetail(body.detail);
  } catch {
    /* ignore */
  }
  return res.statusText || `Request failed (${res.status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(absoluteApiUrl(path), {
    cache: "no-store",
    ...init,
  });
  if (!res.ok) {
    throw new Error(await parseError(res));
  }
  return res.json() as Promise<T>;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export async function uploadFile(file: File): Promise<FileUploadResponse> {
  const form = new FormData();
  form.append("file", file);
  return request<FileUploadResponse>("/api/v1/file/upload", {
    method: "POST",
    body: form,
  });
}

export async function fetchDocuments(): Promise<DocumentListResponse> {
  return request<DocumentListResponse>("/api/v1/documents");
}

export async function fetchDocument(
  documentId: string,
): Promise<DocumentResponse> {
  return request<DocumentResponse>(`/api/v1/documents/${documentId}`);
}

export async function fetchIngestionStatus(
  documentId: string,
): Promise<IngestionStatusResponse> {
  return request<IngestionStatusResponse>(
    `/api/v1/documents/${documentId}/ingestion`,
  );
}

export async function fetchDocumentChunks(
  documentId: string,
): Promise<ChunkListResponse> {
  return request<ChunkListResponse>(`/api/v1/documents/${documentId}/chunks`);
}

export async function fetchDocumentMarkdown(
  documentId: string,
): Promise<MarkdownResponse> {
  return request<MarkdownResponse>(`/api/v1/documents/${documentId}/markdown`);
}

export async function fetchDocumentEmbeddings(
  documentId: string,
): Promise<DocumentEmbeddingsResponse> {
  return request<DocumentEmbeddingsResponse>(
    `/api/v1/documents/${documentId}/embeddings`,
  );
}

export async function fetchChunk(chunkId: string): Promise<ChunkResponse> {
  return request<ChunkResponse>(`/api/v1/chunks/${chunkId}`);
}

export async function fetchChunkEmbedding(
  chunkId: string,
): Promise<ChunkEmbeddingResponse> {
  return request<ChunkEmbeddingResponse>(`/api/v1/chunks/${chunkId}/embedding`);
}

export async function fetchFileLinks(
  documentId: string,
  ttl?: number,
): Promise<FileLinksResponse> {
  const query = ttl != null ? `?ttl=${ttl}` : "";
  return request<FileLinksResponse>(
    `/api/v1/file/${documentId}/links${query}`,
  );
}

export async function deleteDocument(documentId: string): Promise<void> {
  const res = await fetch(absoluteApiUrl(`/api/v1/file/delete/${documentId}`), {
    method: "DELETE",
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(await parseError(res));
  }
}
