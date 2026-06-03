"""Format-specific converters (source -> Markdown).

One file per format. Adding a new format is: drop a ``Converter`` here and
register it in ``parsing/registry.py`` — the shared pipeline needs no changes.
"""

from app.parsing.converters.image import (
    ImageConversionError,
    ImageConverter,
    ImageDecodeError,
)
from app.parsing.converters.markdown import (
    MarkdownConverter,
    MarkdownSourceError,
)
from app.parsing.converters.pdf import (
    ImageDescriber,
    PDFProcessingError,
    PDFProcessor,
    PdfConverter,
)

__all__ = [
    "ImageConversionError",
    "ImageConverter",
    "ImageDecodeError",
    "MarkdownConverter",
    "MarkdownSourceError",
    "ImageDescriber",
    "PDFProcessingError",
    "PDFProcessor",
    "PdfConverter",
]
