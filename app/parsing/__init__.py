"""Multi-format document parsing package.

Two stages, split along their natural seam:

  Phase 1 — format-specific converters (source -> Markdown), in the
    ``converters/`` subpackage and resolved via the registry. PDF, image, and
    Markdown are wired today; audio/text drop in later.
  Phase 2 — shared chunking (Markdown/elements -> embedded SemanticChunks),
    identical for every format.
"""

from app.parsing.base import (
    Converter,
    ConvertedSource,
    DocumentElement,
    ImageBlock,
    ProgressCallback,
    SemanticChunk,
    TableBlock,
    TextBlock,
    TextLine,
)
from app.parsing.chunking import (
    ChunkingError,
    EmbeddingModel,
    SemanticChunker,
)
from app.parsing.markdown import (
    MarkdownBuilder,
    parse_markdown_to_elements,
)
from app.parsing.converters import (
    ImageConversionError,
    ImageConverter,
    ImageDecodeError,
    ImageDescriber,
    MarkdownConverter,
    MarkdownSourceError,
    PDFProcessingError,
    PDFProcessor,
    PdfConverter,
)
from app.parsing.registry import (
    UnsupportedSourceError,
    resolve_converter,
    supported_extensions,
)

__all__ = [
    "Converter",
    "ConvertedSource",
    "DocumentElement",
    "ImageBlock",
    "ProgressCallback",
    "SemanticChunk",
    "TableBlock",
    "TextBlock",
    "TextLine",
    "ChunkingError",
    "EmbeddingModel",
    "SemanticChunker",
    "MarkdownBuilder",
    "parse_markdown_to_elements",
    "ImageConversionError",
    "ImageConverter",
    "ImageDecodeError",
    "ImageDescriber",
    "MarkdownConverter",
    "MarkdownSourceError",
    "PDFProcessingError",
    "PDFProcessor",
    "PdfConverter",
    "UnsupportedSourceError",
    "resolve_converter",
    "supported_extensions",
]
