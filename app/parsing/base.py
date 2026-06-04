"""Shared dataclasses and the converter contract for document parsing.

The ingestion pipeline is split along its natural seam:

  source --> [Converter.convert] --> ConvertedSource --> [chunking] --> chunks
            format-specific (per file type)        shared for every format

This module holds the format-agnostic pieces: the normalized element/chunk
dataclasses consumed by the shared chunker, and the ``Converter`` protocol +
``ConvertedSource`` contract that every format-specific converter implements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable


ProgressCallback = Callable[
    [str, str, int | None, int | None, str | None],
    None,
]


@dataclass(frozen=True)
class TextLine:
    """A single text line extracted from a source page."""

    page_number: int
    bbox: tuple[float, float, float, float]
    text: str
    font_size: float
    # Index of the source block (reading-order rank within the page).
    block_index: int = 0


@dataclass(frozen=True)
class TextBlock:
    """A text block in reading order. ``heading_level`` marks headings."""

    page_number: int
    bbox: tuple[float, float, float, float]
    text: str
    font_size: float
    heading_level: int | None = None


@dataclass(frozen=True)
class TableBlock:
    """A table rendered to Markdown, with its raw rows preserved."""

    page_number: int
    bbox: tuple[float, float, float, float] | None
    rows: list[list[str]]
    markdown: str


@dataclass(frozen=True)
class ImageBlock:
    """An extracted image plus its (optional) VLM description."""

    page_number: int
    bbox: tuple[float, float, float, float]
    filename: str
    path: Path
    # Path used in the Markdown link, relative to output/content/ (<stem>/<file>).
    rel_path: str = ""
    description: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DocumentElement:
    """A normalized element used to build Markdown and chunks in reading order."""

    kind: str
    page_number: int
    y0: float
    content: "TextBlock | TableBlock | ImageBlock"


@dataclass(frozen=True)
class SemanticChunk:
    """A self-contained slice of the document for retrieval/embedding."""

    index: int
    text: str
    page_range: tuple[int, int]
    element_range: tuple[int, int]
    char_range: tuple[int, int]
    bboxes: list[dict[str, Any]]
    filename: str = ""
    stem: str = ""
    page_count: int = 0
    # Embedding of the chunk's full text; persisted to the DB, omitted from JSON.
    embedding: list[float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "filename": self.filename,
            "stem": self.stem,
            "page_count": self.page_count,
            "text": self.text,
            "location": {
                "page_range": list(self.page_range),
                "element_range": list(self.element_range),
                "char_range": list(self.char_range),
                "bboxes": self.bboxes,
            },
        }


@dataclass
class ConvertedSource:
    """The output of a format-specific converter (source -> Markdown).

    ``elements`` carries rich, location-aware elements when the source has
    layout (PDF). For layout-less formats it is ``None`` and the shared pipeline
    derives elements from ``markdown`` instead. ``source_metadata`` is open-ended
    per type (e.g. ``page_count``/``unreadable_pages`` for PDF).
    """

    markdown: str
    source_type: str
    media_type: str
    source_path: str
    markdown_path: Path
    elements: list[DocumentElement] | None = None
    asset_dir: Path | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class Converter(Protocol):
    """Format-specific converter contract (source file -> ConvertedSource)."""

    #: Stable identifier persisted as ``documents.source_type`` (e.g. "pdf").
    source_type: str

    def supports(self, ext: str, mime: str | None) -> bool:
        """Return True when this converter handles the given extension/MIME."""
        ...

    def media_type(self, source_path: Path) -> str:
        """Return the HTTP media type used when streaming the stored source."""
        ...

    def convert(
        self,
        source_path: Path,
        output_dir: Path,
        *,
        describe_images: bool,
        progress_callback: ProgressCallback | None = None,
    ) -> ConvertedSource:
        """Parse ``source_path`` into Markdown (+ elements when available)."""
        ...
