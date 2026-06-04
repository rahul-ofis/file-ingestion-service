export type HealthResponse = {
  status: string;
  supported_extensions: string[];
};

export type FileUploadResponse = {
  document_id: string;
  file_name: string;
  status: string;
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
  status: string;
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
  status: string;
  failure_message: string | null;
  page_count: number;
  unreadable_pages: number[];
  created_at: string | null;
  updated_at: string | null;
};

export type ChunkLocation = {
  page_range: [number, number];
  element_range: [number, number];
  char_range: [number, number];
  bboxes: unknown[];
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
