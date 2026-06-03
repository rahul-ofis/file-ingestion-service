"""Converter registry: resolves a file type to its format-specific converter."""

from __future__ import annotations

from pathlib import Path

from app.parsing.base import Converter
from app.parsing.converters import (
    ImageConverter,
    MarkdownConverter,
    PdfConverter,
)


class UnsupportedSourceError(ValueError):
    """Raised when no registered converter handles a given file type."""


# Ordered list of available converters. The first ``supports()`` match wins.
# Future formats slot in here with no changes to the shared pipeline:
#   AudioConverter(), TextConverter(), ...
CONVERTERS: list[Converter] = [
    PdfConverter(),
    ImageConverter(),
    MarkdownConverter(),
]


def resolve_converter(filename: str, mime: str | None = None) -> Converter:
    """Return the converter for ``filename``/``mime`` or raise on unsupported type.

    Raises:
        UnsupportedSourceError: no registered converter handles the file type
            (the caller should map this to an HTTP 400).
    """

    ext = Path(filename).suffix.lower()
    for converter in CONVERTERS:
        if converter.supports(ext, mime):
            return converter
    raise UnsupportedSourceError(
        f"Unsupported file type: '{ext or filename}'"
        f"{f' ({mime})' if mime else ''}"
    )


def supported_extensions() -> list[str]:
    """Return the sorted set of extensions across all registered converters."""

    exts: set[str] = set()
    for converter in CONVERTERS:
        exts.update(getattr(converter, "_EXTENSIONS", set()))
    return sorted(exts)
