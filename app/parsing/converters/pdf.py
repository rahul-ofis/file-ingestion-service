"""PDF format-specific converter (source -> Markdown + rich elements).

Wraps the PyMuPDF/pdfplumber extraction pipeline (``PDFProcessor``,
``ImageDescriber``) and exposes it through the shared ``Converter`` contract.
PDFs are the one format that yields location-aware ``DocumentElement`` objects
(page numbers + bboxes), so ``PdfConverter`` returns them on ``ConvertedSource``.
"""

from __future__ import annotations

import base64
import json
import logging
import statistics
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable

import fitz
import pdfplumber
import requests
from PIL import Image

from app.parsing.base import (
    ConvertedSource,
    ImageBlock,
    ProgressCallback,
    TableBlock,
    TextBlock,
    TextLine,
)
from app.parsing.markdown import MarkdownBuilder

logger = logging.getLogger(__name__)


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class PDFProcessingError(RuntimeError):
    """Raised when PDF parsing fails."""


class TableExtractionError(RuntimeError):
    """Raised when table extraction fails."""


class ImageExtractionError(RuntimeError):
    """Raised when image extraction fails."""


class VLMAPIError(RuntimeError):
    """Raised when image description through the VLM fails."""


class PDFProcessor:
    """Extracts structured text, tables, and images from a PDF file."""

    # Minimum extractable characters for a page to count as having usable text.
    MIN_PAGE_CHARS = 20

    def __init__(self, input_path: str | Path, output_dir: str | Path = "output") -> None:
        self.input_path = Path(input_path)
        self.output_dir = Path(output_dir)
        self.content_dir = self.output_dir / "content"
        self.output_stem = self._safe_output_stem(self.input_path.stem)
        self.images_dir = self.output_dir / "images" / self.output_stem
        self._document: fitz.Document | None = None
        self.unreadable_pages: list[int] = []

    def load_pdf(self) -> fitz.Document:
        """Load and validate the input PDF."""

        if not self.input_path.exists():
            raise PDFProcessingError(f"PDF file does not exist: {self.input_path}")

        try:
            self._document = fitz.open(self.input_path)
        except Exception as exc:
            raise PDFProcessingError(f"Failed to open PDF: {self.input_path}") from exc

        if self._document.page_count == 0:
            raise PDFProcessingError(f"PDF has no pages: {self.input_path}")

        return self._document

    @property
    def document(self) -> fitz.Document:
        """Return the loaded PyMuPDF document."""

        if self._document is None:
            return self.load_pdf()
        return self._document

    def extract_text(self) -> list[TextBlock]:
        """Extract text blocks with column-aware reading order.

        Pages that yield almost no extractable text (broken font encoding or a
        scanned image) are skipped and recorded in ``self.unreadable_pages`` so a
        warning can be surfaced without making any LLM/OCR calls.
        """

        try:
            raw_blocks: list[TextBlock] = []
            for page_index, page in enumerate(self.document, start=1):
                lines = self._extract_text_lines(page_index, page)
                if self._page_is_unreadable(page, lines):
                    self.unreadable_pages.append(page_index)
                    continue
                raw_blocks.extend(self._lines_to_text_blocks(lines, page.rect.width))
        except Exception as exc:
            raise PDFProcessingError("Failed to extract text from PDF") from exc

        return self._apply_heading_levels(raw_blocks)

    @staticmethod
    def _page_is_unreadable(page: fitz.Page, lines: list[TextLine]) -> bool:
        """Return True when a page has no usable extractable text.

        A page is considered unreadable when it carries visible content (it is
        not simply blank) yet PyMuPDF recovers fewer than ``MIN_PAGE_CHARS``
        characters of text. This catches both scanned pages and PDFs whose
        fonts lack a usable ToUnicode mapping.
        """

        char_count = sum(len(line.text) for line in lines)
        if char_count >= PDFProcessor.MIN_PAGE_CHARS:
            return False

        # A genuinely blank page (no images, no vector drawings) is not an
        # extraction failure, so do not warn about it. A page that renders
        # visible content but yields no text is the case we want to flag.
        has_visible_content = bool(page.get_images()) or bool(page.get_drawings())
        return has_visible_content

    def extract_tables(self) -> list[TableBlock]:
        """Extract tables with pdfplumber and convert them to Markdown."""

        tables: list[TableBlock] = []
        try:
            with pdfplumber.open(self.input_path) as pdf:
                for page_index, page in enumerate(pdf.pages, start=1):
                    for found_table in page.find_tables():
                        rows = found_table.extract()
                        normalized_rows = self._normalize_table_rows(rows)
                        if not normalized_rows:
                            continue
                        tables.append(
                            TableBlock(
                                page_number=page_index,
                                bbox=self._normalize_bbox(found_table.bbox),
                                rows=normalized_rows,
                                markdown=self._table_to_markdown(normalized_rows),
                            )
                        )
        except Exception as exc:
            raise TableExtractionError("Failed to extract tables from PDF") from exc

        return tables

    def extract_images(self) -> list[ImageBlock]:
        """Extract page images to output/content/images as PNG files."""

        images: list[ImageBlock] = []

        try:
            for page_index, page in enumerate(self.document, start=1):
                image_infos = page.get_image_info(xrefs=True)
                for image_info in image_infos:
                    xref = image_info.get("xref")
                    bbox = self._normalize_bbox(image_info.get("bbox"))
                    if not xref:
                        continue

                    # Create the asset dir lazily, only once we have an image to
                    # write, so PDFs without images leave no empty directory.
                    self.images_dir.mkdir(parents=True, exist_ok=True)
                    filename = f"{self.output_stem}_{len(images) + 1}.png"
                    image_path = self.images_dir / filename
                    pixmap = fitz.Pixmap(self.document, xref)

                    if pixmap.alpha or pixmap.n >= 4:
                        pixmap = fitz.Pixmap(fitz.csRGB, pixmap)

                    pixmap.save(image_path)
                    self._ensure_png_is_readable(image_path)
                    images.append(
                        ImageBlock(
                            page_number=page_index,
                            bbox=bbox,
                            filename=filename,
                            path=image_path,
                            rel_path=f"{self.output_stem}/{filename}",
                        )
                    )
        except Exception as exc:
            raise ImageExtractionError("Failed to extract images from PDF") from exc

        return images

    def close(self) -> None:
        """Close the loaded PDF document."""

        if self._document is not None:
            self._document.close()
            self._document = None

    def _extract_text_lines(self, page_number: int, page: fitz.Page) -> list[TextLine]:
        # sort=True orders blocks in natural reading flow, which fixes wrapped
        # lines and out-of-order fragments on single-column pages. Column-aware
        # ordering downstream keys off bbox geometry and is unaffected by sort.
        text_dict = page.get_text("dict", sort=True)
        lines: list[TextLine] = []

        for block_index, block in enumerate(text_dict.get("blocks", [])):
            if block.get("type") != 0:
                continue

            for line in block.get("lines", []):
                spans = line.get("spans", [])
                line_text = "".join(span.get("text", "") for span in spans).strip()
                if not line_text:
                    continue

                font_sizes = [float(span.get("size", 0.0)) for span in spans]
                candidate = TextLine(
                    page_number=page_number,
                    bbox=self._normalize_bbox(line.get("bbox")),
                    text=line_text,
                    block_index=block_index,
                    font_size=max(font_sizes) if font_sizes else 0.0,
                )
                lines = self._add_deduplicated_line(lines, candidate)

        return lines

    @classmethod
    def _lines_to_text_blocks(cls, lines: list[TextLine], page_width: float) -> list[TextBlock]:
        if not lines:
            return []

        blocks: list[TextBlock] = []
        sections = cls._split_lines_into_sections(lines)

        for section in sections:
            ordered_lines = cls._order_section_lines(section, page_width)
            section_blocks = cls._group_lines_into_blocks(ordered_lines)
            section_y = min(line.bbox[1] for line in section)

            for index, block in enumerate(section_blocks):
                x0, _y0, x1, y1 = block.bbox
                blocks.append(
                    TextBlock(
                        page_number=block.page_number,
                        bbox=(x0, section_y + (index * 0.01), x1, y1),
                        text=block.text,
                        font_size=block.font_size,
                    )
                )

        return blocks

    @staticmethod
    def _add_deduplicated_line(lines: list[TextLine], candidate: TextLine) -> list[TextLine]:
        for index, existing in enumerate(lines):
            if not PDFProcessor._looks_like_duplicate_line(existing, candidate):
                continue

            if len(candidate.text) > len(existing.text):
                lines[index] = candidate
            return lines

        lines.append(candidate)
        return lines

    @staticmethod
    def _looks_like_duplicate_line(first: TextLine, second: TextLine) -> bool:
        same_position = (
            abs(first.bbox[0] - second.bbox[0]) <= 1.0
            and abs(first.bbox[1] - second.bbox[1]) <= 1.0
            and abs(first.bbox[3] - second.bbox[3]) <= 1.0
        )
        if not same_position:
            return False

        first_text = first.text.strip()
        second_text = second.text.strip()
        return first_text == second_text or first_text in second_text or second_text in first_text

    @classmethod
    def _split_lines_into_sections(cls, lines: list[TextLine]) -> list[list[TextLine]]:
        sorted_lines = sorted(lines, key=lambda line: (line.bbox[1], line.bbox[0]))
        line_heights = [line.bbox[3] - line.bbox[1] for line in sorted_lines if line.bbox[3] > line.bbox[1]]
        median_height = statistics.median(line_heights) if line_heights else 12.0
        section_gap = max(12.0, median_height * 0.85)

        sections: list[list[TextLine]] = []
        current_section: list[TextLine] = []
        current_bottom = 0.0

        for line in sorted_lines:
            if not current_section:
                current_section = [line]
                current_bottom = line.bbox[3]
                continue

            vertical_gap = line.bbox[1] - current_bottom
            if vertical_gap > section_gap:
                sections.append(current_section)
                current_section = [line]
            else:
                current_section.append(line)

            current_bottom = max(current_bottom, line.bbox[3])

        if current_section:
            sections.append(current_section)

        return sections

    @classmethod
    def _order_section_lines(cls, lines: list[TextLine], page_width: float) -> list[TextLine]:
        column_starts = cls._detect_column_starts(lines, page_width)
        if len(column_starts) < 2:
            sidebar_order = cls._order_sidebar_section(lines, page_width)
            if sidebar_order:
                return sidebar_order
            # Single column: trust PyMuPDF's reading-flow block order, using
            # geometry only to break ties within a block.
            return sorted(lines, key=lambda line: (line.block_index, line.bbox[1], line.bbox[0]))

        ordered_lines: list[TextLine] = []
        assigned_ids: set[int] = set()

        for column_start in column_starts:
            column_lines = [
                line
                for line in lines
                if id(line) not in assigned_ids and cls._line_belongs_to_column(line, column_start, column_starts)
            ]
            ordered_lines.extend(sorted(column_lines, key=lambda line: (line.bbox[1], line.bbox[0])))
            assigned_ids.update(id(line) for line in column_lines)

        remaining_lines = [line for line in lines if id(line) not in assigned_ids]
        ordered_lines.extend(sorted(remaining_lines, key=lambda line: (line.bbox[1], line.bbox[0])))
        return ordered_lines

    @staticmethod
    def _order_sidebar_section(lines: list[TextLine], page_width: float) -> list[TextLine] | None:
        sidebar_lines = [
            line
            for line in lines
            if line.bbox[0] <= page_width * 0.22 and (line.bbox[2] - line.bbox[0]) <= page_width * 0.2
        ]
        main_lines = [line for line in lines if id(line) not in {id(sidebar) for sidebar in sidebar_lines}]

        if len(sidebar_lines) < 2 or len(main_lines) < 2:
            return None

        sidebar_bottom = max(line.bbox[3] for line in sidebar_lines)
        main_top = min(line.bbox[1] for line in main_lines)
        if main_top > sidebar_bottom:
            return None

        return sorted(sidebar_lines, key=lambda line: (line.bbox[1], line.bbox[0])) + sorted(
            main_lines,
            key=lambda line: (line.bbox[1], line.bbox[0]),
        )

    @staticmethod
    def _detect_column_starts(lines: list[TextLine], page_width: float) -> list[float]:
        candidates = [
            line.bbox[0]
            for line in lines
            if (line.bbox[2] - line.bbox[0]) <= page_width * 0.55 and line.font_size <= 24
        ]
        if len(candidates) < 4:
            return []

        clusters: list[list[float]] = []
        for x0 in sorted(candidates):
            if not clusters or abs(statistics.median(clusters[-1]) - x0) > 36:
                clusters.append([x0])
            else:
                clusters[-1].append(x0)

        starts = [statistics.median(cluster) for cluster in clusters if len(cluster) >= 2]
        return starts if len(starts) >= 2 else []

    @staticmethod
    def _line_belongs_to_column(line: TextLine, column_start: float, column_starts: list[float]) -> bool:
        nearest_start = min(column_starts, key=lambda start: abs(line.bbox[0] - start))
        return nearest_start == column_start and abs(line.bbox[0] - column_start) <= 48

    @classmethod
    def _group_lines_into_blocks(cls, lines: list[TextLine]) -> list[TextBlock]:
        if not lines:
            return []

        line_heights = [line.bbox[3] - line.bbox[1] for line in lines if line.bbox[3] > line.bbox[1]]
        median_height = statistics.median(line_heights) if line_heights else 12.0
        paragraph_gap = max(9.0, median_height * 0.75)

        grouped_lines: list[list[TextLine]] = []
        current_group: list[TextLine] = []

        for line in lines:
            if not current_group:
                current_group = [line]
                continue

            previous = current_group[-1]
            vertical_gap = line.bbox[1] - previous.bbox[3]
            x_shift = abs(line.bbox[0] - previous.bbox[0])
            starts_new_group = (
                vertical_gap >= paragraph_gap
                or x_shift > 48
                or line.bbox[1] < previous.bbox[1]
                or (vertical_gap >= paragraph_gap * 0.5 and cls._looks_like_paragraph_lead(line.text))
            )

            if starts_new_group:
                grouped_lines.append(current_group)
                current_group = [line]
            else:
                current_group.append(line)

        if current_group:
            grouped_lines.append(current_group)

        return [cls._line_group_to_text_block(group) for group in grouped_lines]

    @staticmethod
    def _looks_like_paragraph_lead(text: str) -> bool:
        prefix, separator, _rest = text.partition(":")
        if not separator:
            return False

        words = prefix.split()
        if not 1 <= len(words) <= 6:
            return False

        return prefix[:1].isupper() or prefix[:1].isdigit()

    @staticmethod
    def _line_group_to_text_block(lines: list[TextLine]) -> TextBlock:
        x0 = min(line.bbox[0] for line in lines)
        y0 = min(line.bbox[1] for line in lines)
        x1 = max(line.bbox[2] for line in lines)
        y1 = max(line.bbox[3] for line in lines)
        return TextBlock(
            page_number=lines[0].page_number,
            bbox=(x0, y0, x1, y1),
            text="\n".join(line.text for line in lines),
            font_size=max(line.font_size for line in lines),
        )

    @staticmethod
    def _apply_heading_levels(blocks: list[TextBlock]) -> list[TextBlock]:
        font_sizes = [block.font_size for block in blocks if block.font_size > 0]
        if not font_sizes:
            return blocks

        body_size = statistics.median(font_sizes)
        unique_heading_sizes = sorted(
            {size for size in font_sizes if size >= body_size * 1.15},
            reverse=True,
        )

        def heading_level(block: TextBlock) -> int | None:
            if block.font_size < body_size * 1.15:
                return None
            if len(block.text) > 160:
                return None
            if block.text.count("\n") > 2:
                return None

            rank = unique_heading_sizes.index(block.font_size) if block.font_size in unique_heading_sizes else 2
            return min(rank + 1, 3)

        return [
            TextBlock(
                page_number=block.page_number,
                bbox=block.bbox,
                text=block.text,
                font_size=block.font_size,
                heading_level=heading_level(block),
            )
            for block in blocks
        ]

    @staticmethod
    def _normalize_bbox(raw_bbox: Iterable[float] | None) -> tuple[float, float, float, float]:
        if raw_bbox is None:
            return (0.0, 0.0, 0.0, 0.0)
        x0, y0, x1, y1 = raw_bbox
        return (float(x0), float(y0), float(x1), float(y1))

    @staticmethod
    def _normalize_table_rows(rows: list[list[Any]] | None) -> list[list[str]]:
        if not rows:
            return []

        normalized = [
            [str(cell).strip().replace("\n", "<br>") if cell is not None else "" for cell in row]
            for row in rows
        ]
        return [row for row in normalized if any(cell for cell in row)]

    @staticmethod
    def _table_to_markdown(rows: list[list[str]]) -> str:
        column_count = max(len(row) for row in rows)
        padded_rows = [row + [""] * (column_count - len(row)) for row in rows]
        header = padded_rows[0]
        separator = ["---"] * column_count
        body = padded_rows[1:]

        def render_row(row: list[str]) -> str:
            escaped = [cell.replace("|", "\\|") for cell in row]
            return "| " + " | ".join(escaped) + " |"

        lines = [render_row(header), render_row(separator)]
        lines.extend(render_row(row) for row in body)
        return "\n".join(lines)

    @staticmethod
    def _ensure_png_is_readable(path: Path) -> None:
        with Image.open(path) as image:
            image.verify()

    @staticmethod
    def _safe_output_stem(stem: str) -> str:
        safe_stem = "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in stem)
        return safe_stem.strip("_") or "document"


class ImageDescriber:
    """Uses OpenRouter to generate structured descriptions for extracted images."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int = 60,
    ) -> None:
        from app.config import settings as app_settings

        self.api_key = api_key or app_settings.openrouter_api_key
        self.model = model or app_settings.openrouter_model
        self.timeout_seconds = timeout_seconds

        if not self.api_key:
            raise VLMAPIError("OPENROUTER_API_KEY environment variable is required")

    def describe_images(
        self,
        images: list[ImageBlock],
        progress_callback: ProgressCallback | None = None,
    ) -> list[ImageBlock]:
        """Return image blocks with VLM descriptions attached."""

        described: list[ImageBlock] = []
        for index, image in enumerate(images, start=1):
            try:
                description = self.send_to_vlm(image.path)
            except VLMAPIError as exc:
                # One bad image must not abort the whole document. Degrade to a
                # placeholder description and keep going.
                print(f"Warning: VLM description failed for {image.filename}: {exc}")
                description = {
                    "summary": "Image description unavailable.",
                    "details": "",
                    "objects": [],
                }
            described.append(replace(image, description=description))
            if progress_callback:
                progress_callback(
                    "describing_images",
                    f"Described image {index} of {len(images)}",
                    index,
                    len(images),
                    "images",
                )
        return described

    def send_to_vlm(self, image_path: str | Path) -> dict[str, Any]:
        """Send a single image to the VLM and return parsed JSON output."""

        image_path = Path(image_path)
        encoded_image = self._encode_image(image_path)
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": self._prompt()},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{encoded_image}",
                            },
                        },
                    ],
                }
            ],
            "temperature": 0.2,
        }

        try:
            response = requests.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise VLMAPIError(f"OpenRouter request failed for image: {image_path}") from exc

        if response.status_code >= 400:
            raise VLMAPIError(
                f"OpenRouter API returned HTTP {response.status_code}: {response.text}"
            )

        try:
            response_data = response.json()
            content = response_data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise VLMAPIError(f"OpenRouter returned an invalid response: {response.text}") from exc

        return self.parse_response(content)

    def parse_response(self, content: str) -> dict[str, Any]:
        """Parse and validate the strict VLM JSON response."""

        cleaned = self._strip_code_fences(content)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise VLMAPIError(f"VLM response was not valid JSON: {content}") from exc

        required_keys = {"summary", "details", "objects"}
        missing = required_keys - set(parsed)
        if missing:
            raise VLMAPIError(f"VLM response missing required keys: {sorted(missing)}")
        if not isinstance(parsed["objects"], list):
            raise VLMAPIError("VLM response field 'objects' must be a list")

        return {
            "summary": str(parsed["summary"]).strip(),
            "details": str(parsed["details"]).strip(),
            "objects": [str(item).strip() for item in parsed["objects"]],
        }

    @staticmethod
    def _encode_image(image_path: Path) -> str:
        try:
            return base64.b64encode(image_path.read_bytes()).decode("ascii")
        except OSError as exc:
            raise VLMAPIError(f"Failed to read image for VLM: {image_path}") from exc

    @staticmethod
    def _strip_code_fences(content: str) -> str:
        stripped = content.strip()
        if not stripped.startswith("```"):
            return stripped

        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()

    @staticmethod
    def _prompt() -> str:
        return (
            "Describe this document image for Markdown reconstruction. "
            "Return STRICT JSON only, with exactly these keys: summary, details, objects. "
            "For simple images, keep details brief. For complex diagrams, charts, screenshots, "
            "or forms, provide a structured explanation that preserves labels, relationships, "
            "visible text, and important visual hierarchy. Use this exact schema: "
            '{"summary":"...","details":"...","objects":["...","..."]}'
        )


class PdfConverter:
    """``Converter`` implementation for PDF sources (rich, location-aware)."""

    source_type = "pdf"
    _EXTENSIONS = {".pdf"}
    _MIME_TYPES = {"application/pdf"}

    def supports(self, ext: str, mime: str | None) -> bool:
        if ext.lower() in self._EXTENSIONS:
            return True
        return bool(mime) and mime.lower() in self._MIME_TYPES

    def media_type(self, source_path: Path) -> str:
        return "application/pdf"

    def convert(
        self,
        source_path: Path,
        output_dir: Path,
        *,
        describe_images: bool,
        progress_callback: ProgressCallback | None = None,
    ) -> ConvertedSource:
        """Parse a PDF into Markdown plus rich ``DocumentElement`` objects."""

        processor = PDFProcessor(input_path=source_path, output_dir=output_dir)
        processor.content_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = processor.content_dir / f"{processor.output_stem}.md"

        try:
            processor.load_pdf()
            page_count = processor.document.page_count
            if progress_callback:
                progress_callback(
                    "extracting_content",
                    f"Extracting content from {page_count} PDF pages",
                    0,
                    page_count,
                    "pages",
                )
            text_blocks = processor.extract_text()
            table_blocks = processor.extract_tables()
            image_blocks = processor.extract_images()
            if progress_callback:
                progress_callback(
                    "extracting_content",
                    f"Extracted content from {page_count} PDF pages",
                    page_count,
                    page_count,
                    "pages",
                )

            described_images = image_blocks
            if image_blocks and describe_images:
                try:
                    if progress_callback:
                        progress_callback(
                            "describing_images",
                            f"Describing {len(image_blocks)} extracted images",
                            0,
                            len(image_blocks),
                            "images",
                        )
                    described_images = ImageDescriber().describe_images(
                        image_blocks,
                        progress_callback=progress_callback,
                    )
                except Exception:
                    logger.warning(
                        "Image descriptions unavailable, continuing without VLM output",
                        exc_info=True,
                    )

            if progress_callback:
                progress_callback(
                    "building_markdown",
                    "Building normalized Markdown and document elements",
                    None,
                    None,
                    None,
                )
            elements = MarkdownBuilder.merge_elements(
                text_blocks=text_blocks,
                image_blocks=described_images,
                table_blocks=table_blocks,
            )
            markdown = MarkdownBuilder().build_markdown(
                text_blocks=text_blocks,
                image_blocks=described_images,
                table_blocks=table_blocks,
            )
            markdown_path.write_text(markdown, encoding="utf-8")
        finally:
            processor.close()

        return ConvertedSource(
            markdown=markdown,
            source_type=self.source_type,
            media_type="application/pdf",
            source_path=str(source_path),
            markdown_path=markdown_path,
            elements=elements,
            asset_dir=processor.images_dir if image_blocks else None,
            source_metadata={
                "page_count": page_count,
                "unreadable_pages": list(getattr(processor, "unreadable_pages", []) or []),
            },
        )
