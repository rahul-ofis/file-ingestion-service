"""Shared Markdown helpers used by every format.

Two inverse halves of one concern:

  - ``MarkdownBuilder`` renders structured, location-aware elements (from a PDF)
    *into* Markdown.
  - ``parse_markdown_to_elements`` parses plain Markdown *back into*
    ``DocumentElement`` objects, so layout-less sources (Markdown/image/audio
    uploads) reach the same ``SemanticChunker`` as PDFs.
"""

from __future__ import annotations

import re

from app.parsing.base import (
    DocumentElement,
    ImageBlock,
    TableBlock,
    TextBlock,
)


class MarkdownBuilder:
    """Builds the final Markdown document from extracted elements."""

    def build_markdown(
        self,
        text_blocks: list[TextBlock],
        image_blocks: list[ImageBlock],
        table_blocks: list[TableBlock],
    ) -> str:
        """Build Markdown in logical reading order."""

        elements = self.merge_elements(text_blocks, image_blocks, table_blocks)
        parts = [self.render_element(element) for element in elements]
        return "\n\n".join(part for part in parts if part).strip() + "\n"

    @classmethod
    def render_element(cls, element: DocumentElement) -> str:
        """Render a single document element to its Markdown string."""

        if element.kind == "text":
            return cls._render_text(element.content)
        if element.kind == "image":
            return cls._render_image(element.content)
        if element.kind == "table":
            return cls._render_table(element.content)
        return ""

    def insert_images(self, markdown: str, image_blocks: list[ImageBlock]) -> str:
        """Append image Markdown snippets to an existing Markdown string."""

        image_markdown = "\n\n".join(self._render_image(image) for image in image_blocks)
        if not image_markdown:
            return markdown
        return markdown.rstrip() + "\n\n" + image_markdown + "\n"

    def insert_tables(self, markdown: str, table_blocks: list[TableBlock]) -> str:
        """Append table Markdown snippets to an existing Markdown string."""

        table_markdown = "\n\n".join(self._render_table(table) for table in table_blocks)
        if not table_markdown:
            return markdown
        return markdown.rstrip() + "\n\n" + table_markdown + "\n"

    @classmethod
    def merge_elements(
        cls,
        text_blocks: list[TextBlock],
        image_blocks: list[ImageBlock],
        table_blocks: list[TableBlock],
    ) -> list[DocumentElement]:
        elements: list[DocumentElement] = []

        # Drop text that lives inside a detected table region so the same
        # content is not emitted twice (once as a table, once as loose text).
        table_regions = [
            (block.page_number, block.bbox) for block in table_blocks if block.bbox
        ]
        for block in text_blocks:
            if cls._block_inside_table(block, table_regions):
                continue
            elements.append(DocumentElement("text", block.page_number, block.bbox[1], block))
        for block in image_blocks:
            elements.append(DocumentElement("image", block.page_number, block.bbox[1], block))
        for block in table_blocks:
            y0 = block.bbox[1] if block.bbox else 0.0
            elements.append(DocumentElement("table", block.page_number, y0, block))

        return sorted(elements, key=lambda item: (item.page_number, item.y0, item.kind))

    @staticmethod
    def _block_inside_table(
        block: TextBlock,
        table_regions: list[tuple[int, tuple[float, float, float, float]]],
    ) -> bool:
        x0, y0, x1, y1 = block.bbox
        center_x = (x0 + x1) / 2
        center_y = (y0 + y1) / 2
        for page_number, (tx0, ty0, tx1, ty1) in table_regions:
            if page_number != block.page_number:
                continue
            if tx0 <= center_x <= tx1 and ty0 <= center_y <= ty1:
                return True
        return False

    @classmethod
    def _render_text(cls, block: TextBlock) -> str:
        text = block.text.strip()
        if not text:
            return ""

        if block.heading_level:
            heading_prefix = "#" * block.heading_level
            heading_text = cls._normalize_paragraph_text(text)
            return f"{heading_prefix} {heading_text}"

        return cls._normalize_paragraph_text(text)

    @staticmethod
    def _normalize_paragraph_text(text: str) -> str:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return ""

        paragraph = lines[0]
        for line in lines[1:]:
            if paragraph.endswith("-") and not paragraph.endswith("--"):
                paragraph = paragraph[:-1] + line
            else:
                paragraph = f"{paragraph} {line}"

        return " ".join(paragraph.split())

    @staticmethod
    def _render_table(block: TableBlock) -> str:
        return block.markdown.strip()

    @staticmethod
    def _render_image(block: ImageBlock) -> str:
        summary = block.description.get("summary", "")
        details = block.description.get("details", "")
        objects = block.description.get("objects", [])
        object_text = ", ".join(str(item) for item in objects) if objects else ""

        return (
            f"Image: ../images/{block.rel_path or block.filename}\n\n"
            "**Image Description:**\n"
            f"- Summary: {summary}\n"
            f"- Details: {details}\n"
            f"- Objects: {object_text}"
        )


# Reading-order y0 stride between markdown-derived elements. Bboxes are absent
# for non-PDF sources, so a synthetic, monotonically increasing y0 preserves the
# original document order through SemanticChunker's sorting/offset logic.
_MARKDOWN_ELEMENT_Y_STRIDE = 1.0

_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_MARKDOWN_IMAGE_RE = re.compile(r"^!\[[^\]]*\]\([^)]*\)\s*$")


def parse_markdown_to_elements(markdown: str) -> list[DocumentElement]:
    """Split plain Markdown into ordered ``DocumentElement`` objects.

    This is the shared, format-agnostic entry point for sources that have no
    layout (image/audio/text converters emit Markdown rather than rich,
    location-aware elements). Page numbers are ``0`` and bboxes are empty, so the
    downstream ``SemanticChunker`` produces chunks with zeroed/empty location
    fields — exactly what the storage layer already tolerates.

    Recognized block kinds:
      - ATX headings (``#``..``######``) -> heading ``TextBlock``
      - GFM table blocks (consecutive lines starting with ``|``) -> ``TableBlock``
      - Markdown image lines (``![alt](src)``) -> paragraph ``TextBlock`` (the
        link text is preserved; no asset is implied for the refactor pass)
      - everything else, split on blank lines -> paragraph ``TextBlock``
    """

    lines = markdown.splitlines()
    elements: list[DocumentElement] = []
    order = 0

    def empty_bbox() -> tuple[float, float, float, float]:
        return (0.0, 0.0, 0.0, 0.0)

    def add_text(text: str, heading_level: int | None = None) -> None:
        nonlocal order
        stripped = text.strip()
        if not stripped:
            return
        block = TextBlock(
            page_number=0,
            bbox=empty_bbox(),
            text=stripped,
            font_size=0.0,
            heading_level=heading_level,
        )
        elements.append(
            DocumentElement("text", 0, order * _MARKDOWN_ELEMENT_Y_STRIDE, block)
        )
        order += 1

    def add_table(table_lines: list[str]) -> None:
        nonlocal order
        markdown_table = "\n".join(table_lines).strip()
        if not markdown_table:
            return
        rows = [
            [cell.strip() for cell in row.strip().strip("|").split("|")]
            for row in table_lines
            if set(row.strip()) - set("|-: ")  # drop the header separator row
        ]
        block = TableBlock(
            page_number=0,
            bbox=None,
            rows=rows,
            markdown=markdown_table,
        )
        elements.append(
            DocumentElement("table", 0, order * _MARKDOWN_ELEMENT_Y_STRIDE, block)
        )
        order += 1

    index = 0
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            add_text(" ".join(line.strip() for line in paragraph_lines))
            paragraph_lines.clear()

    while index < len(lines):
        raw_line = lines[index]
        stripped = raw_line.strip()

        if not stripped:
            flush_paragraph()
            index += 1
            continue

        heading_match = _ATX_HEADING_RE.match(stripped)
        if heading_match:
            flush_paragraph()
            add_text(heading_match.group(2), heading_level=len(heading_match.group(1)))
            index += 1
            continue

        if _MARKDOWN_IMAGE_RE.match(stripped):
            flush_paragraph()
            add_text(stripped)
            index += 1
            continue

        if stripped.startswith("|"):
            flush_paragraph()
            table_block: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_block.append(lines[index])
                index += 1
            add_table(table_block)
            continue

        paragraph_lines.append(raw_line)
        index += 1

    flush_paragraph()
    return elements
