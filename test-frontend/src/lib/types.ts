export type IngestionLifecycleStatus =
  | "queued"
  | "processing"
  | "completed"
  | "failed";

export type HealthResponse = {
  status: string;
  supported_extensions: string[];
};

export type FileUploadResponse = {
  document_id: string;
  file_name: string;
  status: IngestionLifecycleStatus;
  source_type: string;
  media_type: string;
};

export type FileLinksResponse = {
  document_id: string;
  expires_at: string;
  expires_in: number;
  media_type: string;
  source_url: string;
  image_urls: { filename: string; url: string }[];
};

export type DocumentSummary = {
  document_id: string;
  file_name: string;
  source_type: string | null;
  media_type: string;
  chunk_count: number;
  status: IngestionLifecycleStatus;
  ingestion_stage: string | null;
  completed_stages: string[];
  status_message: string | null;
  failure_code: string | null;
  failure_stage: string | null;
  failure_message: string | null;
  page_count: number;
  created_at: string | null;
  updated_at: string | null;
};

export type DocumentListResponse = {
  status: string;
  document_count: number;
  documents: DocumentSummary[];
};

export type DocumentRecord = {
  document_id: string;
  file_name: string;
  source_type: string | null;
  media_type: string;
  source_metadata: Record<string, unknown>;
  status: IngestionLifecycleStatus;
  ingestion_stage: string | null;
  completed_stages: string[];
  status_message: string | null;
  failure_code: string | null;
  failure_stage: string | null;
  failure_message: string | null;
  page_count: number;
  unreadable_pages: number[];
  created_at: string | null;
  updated_at: string | null;
};

/** One merged bounding box per page for a chunk. Coords are absolute PDF points. */
export type ChunkBbox = {
  page: number;
  bbox: [number, number, number, number];
};

export type ChunkLocation = {
  page_range: [number, number];
  element_range: [number, number];
  char_range: [number, number];
  bboxes: ChunkBbox[];
};

export type ChunkRecord = {
  chunk_id: string;
  document_id: string;
  chunk_index: number;
  index: number;
  text: string;
  location: ChunkLocation;
};

export type DocumentResponse = {
  status: string;
  document: DocumentRecord;
};

export type ChunkListResponse = {
  status: string;
  document_id: string;
  chunk_count: number;
  chunks: ChunkRecord[];
};

export type ChunkResponse = {
  status: string;
  chunk: ChunkRecord;
};

export type ApiError = {
  detail: string | { error?: string };
};

export type MarkdownResponse = {
  status: string;
  document_id: string;
  markdown: string;
};

export type ChunkEmbeddingResponse = {
  status: string;
  chunk_id: string;
  document_id: string;
  chunk_index: number;
  embedding: number[] | null;
};

export type DocumentEmbeddingsResponse = {
  status: string;
  document_id: string;
  embedding_count: number;
  embeddings: {
    chunk_id: string;
    chunk_index: number;
    embedding: number[] | null;
  }[];
};

export type IngestionStatusResponse = {
  document_id: string;
  status: IngestionLifecycleStatus;
  stage: string | null;
  completed_stages: string[];
  message: string | null;
  progress: {
    current: number | null;
    total: number | null;
    unit: string | null;
    percent: number | null;
  };
  failure_code: string | null;
  failure_stage: string | null;
  failure_message: string | null;
  started_at: string | null;
  updated_at: string | null;
  completed_at: string | null;
};
