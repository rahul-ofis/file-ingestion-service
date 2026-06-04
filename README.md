# File Ingestion Service

Standalone, self-contained multi-format file ingestion. Converts an uploaded
source (PDF / image / Markdown) into Markdown, splits it into embedded semantic
chunks, and persists documents + chunks to PostgreSQL. **It stops at the
database — there is no memory/vector-store ingestion.**

Nothing is imported from any external project; the folder can be moved anywhere
and run on its own.

```
upload ──▶ 202 queued ──▶ [background task] ──▶ Markdown + chunks ──▶ Postgres
                              │
source ──▶ [Converter] ──▶ Markdown (+elements) ──▶ [SemanticChunker]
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
   (`EMBEDDING_MODEL`). Embeddings are stored in a native PostgreSQL `vector`
   column on the `chunks` row.
3. **Persist**: `documents` + `chunks` rows in PostgreSQL.

Uploads are capped at 10 MiB and PDFs at 20 pages by default. Accepted uploads
return `202` and run through FastAPI's in-process background tasks. Documents
move through `queued`, `processing`, `completed`, or `failed`; failed
ingestions retain their status/error record while all local artifacts are
removed.

While processing, a lightweight ingestion endpoint reports the current stage,
an honest stage-specific progress count when available, and controlled failure
codes/messages. Stages are `extracting_content`, `describing_images`,
`building_markdown`, `analyzing_content`, `embedding_chunks`,
`persisting_results`, and `cleaning_up`.

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set DATABASE_URL, OPENROUTER_API_KEY, EMBEDDING_MODEL, FILE_SIGNING_SECRET
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

PostgreSQL must be running, the database named in `DATABASE_URL` must exist,
and the configured user must be allowed to run `CREATE EXTENSION vector`.
Alembic owns the database schema; application startup does not create or alter
tables.

### Database migrations

The first migration is `0001_initial_schema`. Apply all pending migrations
before starting the API:

```bash
alembic upgrade head
```

After changing a SQLAlchemy model, generate and review a migration before
applying it:

```bash
alembic revision --autogenerate -m "describe schema change"
alembic upgrade head
```

Useful inspection and rollback commands:

```bash
alembic current
alembic check
alembic downgrade -1
```

### Dev UI (Next.js)

```bash
cd test-frontend && cp .env.local.example .env.local && npm install && npm run dev
```

Opens at http://localhost:3000 (API on port 8000; CORS allows localhost:3000).

## Endpoints (prefix `/api/v1`)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/file/upload` | Store and queue a file. Returns 202. Field: `file` (multipart). 413 over 10 MiB; 422 PDF over 20 pages. |
| DELETE | `/file/delete/{document_id}` | Delete document, chunks (cascade), local assets. |
| GET | `/file/{document_id}/links` | Issue signed URLs for source + extracted images. `?ttl=`. |
| GET | `/files/{document_id}/source` | Stream the source (signed). `?exp&sig`. |
| GET | `/files/{document_id}/images/{filename}` | Stream an extracted PNG (signed). |
| GET | `/documents` | List all documents (summaries, newest first). |
| GET | `/documents/{document_id}` | Document record. |
| GET | `/documents/{document_id}/ingestion` | Lightweight lifecycle stage, progress, and failure status for polling. |
| GET | `/documents/{document_id}/markdown` | Full converted Markdown. |
| GET | `/documents/{document_id}/chunks` | All chunks for a document. |
| GET | `/documents/{document_id}/embeddings` | All chunk IDs/indexes and embeddings for a document. |
| GET | `/chunks/{chunk_id}` | Single chunk record. |
| GET | `/chunks/{chunk_id}/embedding` | Single chunk embedding. |
| GET | `/health` | Health + supported extensions. |

## Schema

- `documents` — `id`, `file_name`, `markdown`, contained artifact paths,
  ingestion status/failure, `source_type`, `media_type`, `source_metadata`
  (JSONB), timestamps.
- `chunks` — `id`, `document_id` (FK, cascade), `chunk_index`, `text`,
  `page/element/char` ranges, `bboxes` (JSONB), `embedding` (`vector`), unique on
  `(document_id, chunk_index)`.

No user/organization scoping. No legacy `pdf_path`/`images_dir` columns.

## Layout

```
app/
  main.py          FastAPI app + lifespan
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
