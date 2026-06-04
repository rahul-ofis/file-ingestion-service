"""Image format-specific converter (image -> VLM description -> Markdown).

Images carry no extractable text, so this converter leans on the OpenRouter VLM
(``ImageDescriber``) to produce a structured description and renders it as
Markdown. The description is the only useful text to embed, so a VLM failure
fails the upload rather than storing an empty chunk.

Output has no layout, so ``ConvertedSource.elements`` is ``None`` and the shared
pipeline derives elements from the Markdown via ``parse_markdown_to_elements``.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.parsing.base import ConvertedSource, ImageBlock, ProgressCallback
from app.parsing.markdown import MarkdownBuilder
from app.parsing.converters.pdf import ImageDescriber, VLMAPIError

logger = logging.getLogger(__name__)


class ImageConversionError(RuntimeError):
    """Raised when an uploaded image cannot be described (VLM failure)."""


class ImageDecodeError(ImageConversionError):
    """Raised when an uploaded image cannot be decoded (bad/corrupt file)."""


class ImageConverter:
    """``Converter`` implementation for standalone image uploads (PNG/JPEG)."""

    source_type = "image"
    _EXTENSIONS = {".png", ".jpg", ".jpeg"}
    _MIME_TYPES = {"image/png", "image/jpeg", "image/jpg"}

    def supports(self, ext: str, mime: str | None) -> bool:
        if ext.lower() in self._EXTENSIONS:
            return True
        return bool(mime) and mime.lower() in self._MIME_TYPES

    def media_type(self, source_path: Path) -> str:
        return "image/jpeg" if source_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"

    def convert(
        self,
        source_path: Path,
        output_dir: Path,
        *,
        describe_images: bool,
        progress_callback: ProgressCallback | None = None,
    ) -> ConvertedSource:
        """Describe the image with the VLM and emit a Markdown description.

        The VLM path is exercised with PNG data URLs, so the source is normalized
        to a PNG asset (under ``output/images/<stem>/``) before description. That
        PNG is also what the image-streaming endpoint serves.
        """

        if progress_callback:
            progress_callback(
                "extracting_content", "Decoding and normalizing image", None, None, None
            )
        stem = self._safe_output_stem(source_path.stem)
        content_dir = output_dir / "content"
        content_dir.mkdir(parents=True, exist_ok=True)
        images_dir = output_dir / "images" / stem
        images_dir.mkdir(parents=True, exist_ok=True)

        png_filename = f"{stem}.png"
        png_path = images_dir / png_filename
        self._write_png(source_path, png_path)

        if not describe_images:
            raise ImageConversionError(
                "Image ingestion requires document_describe_images to be enabled"
            )

        try:
            if progress_callback:
                progress_callback(
                    "describing_images", "Describing image", 0, 1, "images"
                )
            description = ImageDescriber().send_to_vlm(png_path)
            if progress_callback:
                progress_callback(
                    "describing_images", "Image description completed", 1, 1, "images"
                )
        except VLMAPIError as exc:
            raise ImageConversionError(
                f"Image description failed for {source_path.name}: {exc}"
            ) from exc

        if progress_callback:
            progress_callback(
                "building_markdown", "Building Markdown from image description", None, None, None
            )
        image_block = ImageBlock(
            page_number=0,
            bbox=(0.0, 0.0, 0.0, 0.0),
            filename=png_filename,
            path=png_path,
            rel_path=f"{stem}/{png_filename}",
            description=description,
        )
        markdown = MarkdownBuilder.render_element(
            _as_image_element(image_block)
        ).strip() + "\n"

        markdown_path = content_dir / f"{stem}.md"
        markdown_path.write_text(markdown, encoding="utf-8")

        with Image.open(png_path) as img:
            width, height = img.size

        return ConvertedSource(
            markdown=markdown,
            source_type=self.source_type,
            media_type=self.media_type(source_path),
            source_path=str(source_path),
            markdown_path=markdown_path,
            elements=None,
            asset_dir=images_dir,
            source_metadata={"width": width, "height": height},
        )

    @staticmethod
    def _write_png(source_path: Path, png_path: Path) -> None:
        """Decode the upload and re-encode it as RGB PNG (VLM-friendly)."""
        try:
            with Image.open(source_path) as img:
                img.load()
                if img.mode not in {"RGB", "L"}:
                    img = img.convert("RGB")
                img.save(png_path, format="PNG")
        except (UnidentifiedImageError, OSError) as exc:
            raise ImageDecodeError(
                f"Could not decode image {source_path.name}: {exc}"
            ) from exc

    @staticmethod
    def _safe_output_stem(stem: str) -> str:
        safe_stem = "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in stem)
        return safe_stem.strip("_") or "image"


def _as_image_element(image_block: ImageBlock):
    """Wrap an ImageBlock as a DocumentElement for MarkdownBuilder rendering."""
    from app.parsing.base import DocumentElement

    return DocumentElement("image", 0, 0.0, image_block)
