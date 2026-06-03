"""FastAPI application entrypoint for the file-ingestion service."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import storage
from app.parsing import supported_extensions
from app.routes import router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    storage.init_db()
    logger.info("Supported upload extensions: %s", supported_extensions())
    yield


app = FastAPI(title="File Ingestion Service", version="1.0.0", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "supported_extensions": supported_extensions()}
