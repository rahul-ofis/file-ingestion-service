"""Markdown format-specific converter (passthrough into the shared pipeline).

A Markdown upload is already the converter *output*, so there is nothing to
extract — phase 1 is a near no-op. The file is read, normalized, and written to
the content dir; ``elements`` is left ``None`` so the shared pipeline derives
elements via ``parse_markdown_to_elements`` and chunks them like any other
layout-less source.
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.parsing.base import ConvertedSource, ProgressCallback

logger = logging.getLogger(__name__)


class MarkdownSourceError(RuntimeError):
    """Raised when an uploaded Markdown/text file cannot be read."""


class MarkdownConverter:
    """``Converter`` for Markdown uploads — skips phase 1, feeds phase 2."""

    source_type = "markdown"
    _EXTENSIONS = {".md", ".markdown"}
    _MIME_TYPES = {"text/markdown", "text/x-markdown"}

    def supports(self, ext: str, mime: str | None) -> bool:
        if ext.lower() in self._EXTENSIONS:
            return True
        return bool(mime) and mime.lower() in self._MIME_TYPES

    def media_type(self, source_path: Path) -> str:
        return "text/markdown"

    def convert(
        self,
        source_path: Path,
        output_dir: Path,
        *,
        describe_images: bool,
        progress_callback: ProgressCallback | None = None,
    ) -> ConvertedSource:
        """Read the Markdown source and hand it to the shared pipeline as-is."""

        if progress_callback:
            progress_callback(
                "extracting_content", "Reading Markdown source", None, None, None
            )
        try:
            raw = source_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Fall back to a lenient decode so a stray byte does not fail ingest.
            raw = source_path.read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            raise MarkdownSourceError(
                f"Could not read Markdown file {source_path.name}: {exc}"
            ) from exc

        markdown = raw.strip() + "\n"
        if not markdown.strip():
            raise MarkdownSourceError(
                f"Markdown file {source_path.name} is empty"
            )

        stem = self._safe_output_stem(source_path.stem)
        if progress_callback:
            progress_callback(
                "building_markdown", "Normalizing Markdown content", None, None, None
            )
        content_dir = output_dir / "content"
        content_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = content_dir / f"{stem}.md"
        markdown_path.write_text(markdown, encoding="utf-8")

        return ConvertedSource(
            markdown=markdown,
            source_type=self.source_type,
            media_type="text/markdown",
            source_path=str(source_path),
            markdown_path=markdown_path,
            elements=None,  # shared pipeline derives elements from the markdown
            asset_dir=None,
            source_metadata={"char_count": len(markdown)},
        )

    @staticmethod
    def _safe_output_stem(stem: str) -> str:
        safe_stem = "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in stem)
        return safe_stem.strip("_") or "document"
