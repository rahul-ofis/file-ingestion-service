# File Ingestion — Test Frontend

Next.js dev UI for the FastAPI file-ingestion service.

## Prerequisites

- FastAPI API running at `http://localhost:8000` (see repo root `README.md`)
- CORS allows `http://localhost:3000` (configured in `app/main.py`)

## Setup

```bash
cp .env.local.example .env.local
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

## Pages

| Route | Purpose |
| --- | --- |
| `/` | Upload new files |
| `/documents` | List all ingested documents |
| `/documents/[id]` | Document detail, chunks, delete |
| `/documents/[id]/chunks/[chunkId]` | Single chunk detail |

## Features

- Health banner on upload page
- Drag-and-drop upload → document detail page
- Documents table (newest first) with link to each record
- Metadata, collapsible markdown preview, signed file links
- Chunk list and per-chunk detail (location, embedding preview, full text)
- Delete document with confirmation

## Environment

| Variable | Default |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` |
