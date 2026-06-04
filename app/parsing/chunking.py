"""Shared semantic chunking stage (elements -> embedded chunks).

This stage is identical for every source format. It consumes ordered
``DocumentElement`` objects — produced either by a rich converter (PDF) or by
``parse_markdown_to_elements`` — and emits embedded ``SemanticChunk`` objects.

Embeddings are generated via the OpenRouter embeddings API (model from
``EMBEDDING_MODEL``). A custom ``embedding_function`` can be injected for
tests or alternate providers.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.config import settings
from app.openrouter_embeddings import OpenRouterEmbeddingClient, OpenRouterEmbeddingError
from app.parsing.base import DocumentElement, ProgressCallback, SemanticChunk
from app.parsing.markdown import MarkdownBuilder


class ChunkingError(RuntimeError):
    """Raised when semantic chunking cannot run."""


class EmbeddingModel:
    """OpenRouter-backed embedder used by the shared chunker.

    A custom ``embedding_function`` (``list[str] -> list[list[float]]``) can be
    injected for tests or to swap providers; otherwise embeddings are requested
    from OpenRouter using ``settings.embedding_model``.
    """

    def __init__(
        self,
        embedding_function: Any | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout_seconds: int | None = None,
        batch_size: int | None = None,
    ) -> None:
        self._embedding_function = embedding_function
        self._client_kwargs = {
            "api_key": api_key,
            "model": model or settings.embedding_model,
            "timeout_seconds": timeout_seconds,
            "batch_size": batch_size,
        }

    def _ensure_embedding_function(self) -> Any:
        if self._embedding_function is None:
            client = OpenRouterEmbeddingClient(**self._client_kwargs)
            self._embedding_function = client.encode
        return self._embedding_function

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return L2-normalized embeddings so dot product equals cosine."""

        if not texts:
            return []
        embedding_function = self._ensure_embedding_function()
        try:
            vectors = embedding_function(texts)
        except OpenRouterEmbeddingError as exc:
            raise ChunkingError(f"Failed to generate embeddings: {exc}") from exc
        except Exception as exc:
            raise ChunkingError(f"Failed to generate embeddings: {exc}") from exc
        return [self._l2_normalize(list(map(float, vector))) for vector in vectors]

    @staticmethod
    def _l2_normalize(vector: list[float]) -> list[float]:
        norm = sum(value * value for value in vector) ** 0.5
        if norm == 0:
            return vector
        return [value / norm for value in vector]


class SemanticChunker:
    """Splits ordered document elements into meaning-based semantic chunks.

    Each text element is embedded via OpenRouter. A new chunk starts when the
    cosine similarity between the incoming text and the current chunk's running
    context drops below ``similarity_threshold`` (a topic shift), or when adding
    the element would exceed ``max_chars``. Headings always start a fresh chunk
    and are prepended for context. Image blocks and tables are atomic: their
    rendered text is never split across chunks and they never trigger a
    similarity break.
    """

    def __init__(
        self,
        embedding_model: EmbeddingModel | None = None,
        similarity_threshold: float = 0.3,
        target_chars: int = 1500,
        max_chars: int = 2500,
        progress_callback: ProgressCallback | None = None,
    ) -> None:
        self.embedding_model = embedding_model or EmbeddingModel()
        self.similarity_threshold = similarity_threshold
        self.target_chars = target_chars
        self.max_chars = max_chars
        self.progress_callback = progress_callback

    def chunk(
        self,
        elements: list[DocumentElement],
        filename: str = "",
        stem: str = "",
        page_count: int = 0,
    ) -> list[SemanticChunk]:
        rendered_elements = self._render_elements(elements)
        if not rendered_elements:
            return []

        rendered_elements = self._embed_text_elements(rendered_elements)
        # Character offset of each rendered element within the combined markdown
        # (parts joined by "\n\n"), so a chunk can report where its elements sit
        # in the .md file. The heading prepended for context and the final
        # strip() mean a chunk's `text` is not byte-identical to that slice.
        char_starts, char_ends = self._element_char_offsets(rendered_elements)

        chunks: list[SemanticChunk] = []
        current_parts: list[str] = []
        current_pages: list[int] = []
        current_indices: list[int] = []
        current_heading: str | None = None
        heading_in_chunk = False
        context_embedding: list[float] | None = None

        def flush() -> None:
            nonlocal current_parts, current_pages, current_indices
            nonlocal heading_in_chunk, context_embedding
            if not current_parts:
                return
            body = "\n\n".join(current_parts)
            if current_heading and not heading_in_chunk:
                body = f"{current_heading}\n\n{body}"
            page_range = (min(current_pages), max(current_pages))
            element_range = (current_indices[0], current_indices[-1])
            char_range = (char_starts[current_indices[0]], char_ends[current_indices[-1]])
            bboxes = self._chunk_bboxes(rendered_elements, current_indices)
            chunks.append(
                SemanticChunk(
                    index=len(chunks),
                    text=body.strip(),
                    page_range=page_range,
                    element_range=element_range,
                    char_range=char_range,
                    bboxes=bboxes,
                    filename=filename,
                    stem=stem,
                    page_count=page_count,
                )
            )
            current_parts = []
            current_pages = []
            current_indices = []
            heading_in_chunk = False
            context_embedding = None

        def current_length() -> int:
            return sum(len(part) for part in current_parts) + 2 * max(len(current_parts) - 1, 0)

        for index, (element, rendered, embedding) in enumerate(rendered_elements):
            is_heading = element.kind == "text" and element.content.heading_level is not None
            is_atomic = element.kind in {"image", "table"}

            # Headings open a new section so they lead their own chunk.
            if is_heading and current_parts:
                flush()

            # Size guard: never let a chunk exceed the hard cap (unless a single
            # oversized element must stand alone).
            if current_parts and current_length() + len(rendered) + 2 > self.max_chars:
                flush()

            # Topic-shift break: only for ordinary text once the chunk has some
            # content. Atomic elements and headings never trigger this.
            elif (
                current_parts
                and not is_atomic
                and not is_heading
                and embedding is not None
                and context_embedding is not None
                and current_length() >= self.target_chars // 2
                and self._cosine(embedding, context_embedding) < self.similarity_threshold
            ):
                flush()

            current_parts.append(rendered)
            current_pages.append(element.page_number)
            current_indices.append(index)
            if is_heading:
                current_heading = rendered
                heading_in_chunk = True
            if embedding is not None:
                context_embedding = embedding
            if self.progress_callback and (
                index == len(rendered_elements) - 1 or (index + 1) % 10 == 0
            ):
                self.progress_callback(
                    "analyzing_content",
                    f"Analyzed {index + 1} of {len(rendered_elements)} document elements",
                    index + 1,
                    len(rendered_elements),
                    "elements",
                )

        flush()
        return self._attach_chunk_embeddings(chunks)

    def _attach_chunk_embeddings(self, chunks: list[SemanticChunk]) -> list[SemanticChunk]:
        """Re-embed each finished chunk's full text for storage/retrieval."""

        if not chunks:
            return chunks
        if self.progress_callback:
            self.progress_callback(
                "embedding_chunks",
                f"Generating embeddings for {len(chunks)} finalized chunks",
                0,
                len(chunks),
                "chunks",
            )
        vectors = self.embedding_model.encode([chunk.text for chunk in chunks])
        if self.progress_callback:
            self.progress_callback(
                "embedding_chunks",
                f"Generated embeddings for {len(chunks)} finalized chunks",
                len(chunks),
                len(chunks),
                "chunks",
            )
        return [
            replace(chunk, embedding=vector) for chunk, vector in zip(chunks, vectors)
        ]

    @staticmethod
    def _element_char_offsets(
        rendered_elements: list[tuple[DocumentElement, str, list[float] | None]],
    ) -> tuple[list[int], list[int]]:
        starts: list[int] = []
        ends: list[int] = []
        offset = 0
        for position, (_element, rendered, _e) in enumerate(rendered_elements):
            if position > 0:
                offset += 2  # the "\n\n" separator between parts
            starts.append(offset)
            offset += len(rendered)
            ends.append(offset)
        return starts, ends

    @staticmethod
    def _chunk_bboxes(
        rendered_elements: list[tuple[DocumentElement, str, list[float] | None]],
        indices: list[int],
    ) -> list[dict[str, Any]]:
        by_page: dict[int, list[tuple[float, float, float, float]]] = {}
        for index in indices:
            element = rendered_elements[index][0]
            bbox = getattr(element.content, "bbox", None)
            if not bbox or bbox == (0.0, 0.0, 0.0, 0.0):
                continue
            by_page.setdefault(element.page_number, []).append(bbox)

        boxes: list[dict[str, Any]] = []
        for page in sorted(by_page):
            page_boxes = by_page[page]
            boxes.append(
                {
                    "page": page,
                    "bbox": [
                        min(b[0] for b in page_boxes),
                        min(b[1] for b in page_boxes),
                        max(b[2] for b in page_boxes),
                        max(b[3] for b in page_boxes),
                    ],
                }
            )
        return boxes

    @staticmethod
    def _render_elements(
        elements: list[DocumentElement],
    ) -> list[tuple[DocumentElement, str, None]]:
        rendered: list[tuple[DocumentElement, str, None]] = []
        for element in elements:
            text = MarkdownBuilder.render_element(element)
            if text:
                rendered.append((element, text, None))
        return rendered

    def _embed_text_elements(
        self,
        rendered_elements: list[tuple[DocumentElement, str, None]],
    ) -> list[tuple[DocumentElement, str, list[float] | None]]:
        text_indices = [
            index
            for index, (element, _text, _e) in enumerate(rendered_elements)
            if element.kind == "text"
        ]
        if self.progress_callback:
            self.progress_callback(
                "analyzing_content",
                f"Generating semantic signals for {len(text_indices)} text elements",
                0,
                len(text_indices),
                "elements",
            )
        embeddings = self.embedding_model.encode(
            [rendered_elements[index][1] for index in text_indices]
        )
        by_index = dict(zip(text_indices, embeddings))
        return [
            (element, text, by_index.get(index))
            for index, (element, text, _e) in enumerate(rendered_elements)
        ]

    @staticmethod
    def _cosine(first: list[float], second: list[float]) -> float:
        # Embeddings are already L2-normalized, so the dot product is cosine.
        return sum(a * b for a, b in zip(first, second))
