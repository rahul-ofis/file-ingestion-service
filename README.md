# File Ingestion Service

Standalone, self-contained multi-format file ingestion. Converts an uploaded
source (PDF / image / Markdown) into Markdown, splits it into embedded semantic
chunks, and persists documents + chunks to PostgreSQL. **It stops at the
database — there is no memory/vector-store ingestion.**

Nothing is imported from any external project; the folder can be moved anywhere
and run on its own.

```
source ──▶ [Converter] ──▶ Markdown (+elements) ──▶ [SemanticChunker] ──▶ Postgres
        format-specific (per type)                shared for every format
```

## Pipeline

1. **Convert** (format-specific): the converter resolved from the registry turns
   the upload into Markdown. PDFs yield rich, location-aware elements (page
   numbers + bboxes); layout-less formats (image/markdown) derive elements from
   the Markdown via `parse_markdown_to_elements`.
   - **PDF** — PyMuPDF/pdfplumber text+tables+images; optional OpenRouter VLM
     figure descriptions.
   - **Image** (`.png/.jpg/.jpeg`) — described by the OpenRouter VLM; the
     description is what gets embedded.
   - **Markdown** (`.md/.markdown`) — passthrough into chunking.
2. **Chunk + embed** (shared): `SemanticChunker` splits elements on topic shifts
   / headings / size, embedding each chunk via the OpenRouter embeddings API
   (`EMBEDDING_MODEL`). Embeddings are stored on the `chunks` row.
3. **Persist**: `documents` + `chunks` rows in PostgreSQL.

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set DATABASE_URL, OPENROUTER_API_KEY, EMBEDDING_MODEL, FILE_SIGNING_SECRET
uvicorn app.main:app --reload --port 8000
```

The schema is created (and self-healed) on startup. PostgreSQL must be running
and reachable at `DATABASE_URL`.

### Dev UI (Next.js)

```bash
cd test-frontend && cp .env.local.example .env.local && npm install && npm run dev
```

Opens at http://localhost:3000 (API on port 8000; CORS allows localhost:3000).

## Endpoints (prefix `/api/v1`)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/file/upload` | Upload a file, parse + embed chunks, persist. Field: `file` (multipart). 400 unsupported/empty/undecodable; 502 VLM failure. |
| DELETE | `/file/delete/{document_id}` | Delete document, chunks (cascade), local assets. |
| GET | `/file/{document_id}/links` | Issue signed URLs for source + extracted images. `?ttl=`. |
| GET | `/files/{document_id}/source` | Stream the source (signed). `?exp&sig`. |
| GET | `/files/{document_id}/images/{filename}` | Stream an extracted PNG (signed). |
| GET | `/documents` | List all documents (summaries, newest first). |
| GET | `/documents/{document_id}` | Document record. |
| GET | `/documents/{document_id}/chunks` | All chunks for a document. |
| GET | `/chunks/{chunk_id}` | Single chunk record. |
| GET | `/health` | Health + supported extensions. |

## Schema

- `documents` — `id`, `file_name`, `markdown`, `source_path`, `source_type`,
  `media_type`, `asset_dir`, `source_metadata` (JSONB), timestamps.
- `chunks` — `id`, `document_id` (FK, cascade), `chunk_index`, `text`,
  `page/element/char` ranges, `bboxes` (JSONB), `embedding` (JSONB), unique on
  `(document_id, chunk_index)`.

No user/organization scoping. No legacy `pdf_path`/`images_dir` columns.

## Layout

```
app/
  main.py          FastAPI app + lifespan (init db)
  config.py        env-driven settings
  openrouter_embeddings.py  OpenRouter /v1/embeddings client
  db.py            engine/session + declarative base
  routes.py        all HTTP endpoints
  schemas.py       pydantic request/response models
  file_signing.py  HMAC signed-URL helpers
  storage.py       DocumentModel, ChunkModel + CRUD
  ingestion.py     save_upload, convert_source, chunk_converted_source
  parsing/
    base.py        dataclasses + Converter protocol
    markdown.py    MarkdownBuilder + parse_markdown_to_elements
    chunking.py    SemanticChunker + OpenRouter EmbeddingModel
    registry.py    type detection -> converter
    converters/
      pdf.py  image.py  markdown.py
```
