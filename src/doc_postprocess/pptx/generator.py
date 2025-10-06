"""PPTX document generator."""

import logging
from pathlib import Path

from ..core.base_generator import BaseDocumentGenerator
from src.core.schemas import MaskingResult

logger = logging.getLogger(__name__)


class PPTXGenerator(BaseDocumentGenerator):
    """Generate masked PPTX files."""

    def get_file_extension(self) -> str:
        return ".pptx"

    def generate(
        self,
        masking_result: MaskingResult,
        file_id: str,
        original_filename: str = None,
        **kwargs,
    ) -> Path:
        """Create a PPTX file populated with masked content."""
        try:
            from pptx import Presentation
            from pptx.enum.shapes import PP_PLACEHOLDER
            from pptx.util import Inches
        except ImportError as exc:
            logger.error("python-pptx is required to generate PPTX files")
            raise ImportError("Missing dependency python-pptx: pip install python-pptx") from exc

        presentation = Presentation()
        layout_index = 1 if len(presentation.slide_layouts) > 1 else 0
        output_file = self.get_output_path(file_id)

        current_slide = None
        current_text_frame = None
        content_added = False

        for block in masking_result.masked_blocks:
            if not block.masked_content or not block.masked_content.strip():
                continue

            content = self._clean_content(block.masked_content)
            if not content:
                continue

            if block.block_type == "heading":
                current_slide = presentation.slides.add_slide(presentation.slide_layouts[layout_index])
                current_text_frame = self._get_body_text_frame(current_slide, PP_PLACEHOLDER)

                title_shape = current_slide.shapes.title
                if title_shape is not None:
                    title_shape.text = content
                else:
                    self._set_title_placeholder(current_slide, content, PP_PLACEHOLDER)

                content_added = True
            else:
                if current_slide is None:
                    current_slide = presentation.slides.add_slide(presentation.slide_layouts[layout_index])
                    current_text_frame = self._get_body_text_frame(current_slide, PP_PLACEHOLDER)

                if current_text_frame is None:
                    current_text_frame = self._add_fallback_textbox(current_slide, Inches)

                self._append_text(current_text_frame, content)
                content_added = True

        if not content_added:
            slide = presentation.slides.add_slide(presentation.slide_layouts[layout_index])
            title_shape = slide.shapes.title
            if title_shape is not None:
                title_shape.text = "Masked Content"

            body_frame = self._get_body_text_frame(slide, PP_PLACEHOLDER)
            if body_frame is None:
                body_frame = self._add_fallback_textbox(slide, Inches)
            self._append_text(body_frame, "No masked content available.")

        presentation.save(str(output_file))
        logger.info("Generated PPTX file: %s", output_file)
        return output_file

    def _get_body_text_frame(self, slide, placeholder_enum):
        """Return the body placeholder text frame when present."""
        for placeholder in slide.shapes.placeholders:
            if placeholder.placeholder_format.type == placeholder_enum.BODY:
                return placeholder.text_frame
        return None

    def _set_title_placeholder(self, slide, text: str, placeholder_enum) -> None:
        """Fill a title-related placeholder when the dedicated title is absent."""
        for placeholder in slide.shapes.placeholders:
            placeholder_type = placeholder.placeholder_format.type
            if placeholder_type in {placeholder_enum.TITLE, placeholder_enum.CENTER_TITLE}:
                text_frame = getattr(placeholder, "text_frame", None)
                if text_frame is not None:
                    text_frame.text = text
                    return

    def _add_fallback_textbox(self, slide, Inches):
        """Create a textbox if the slide layout lacks a body placeholder."""
        textbox = slide.shapes.add_textbox(Inches(1), Inches(1.5), Inches(8), Inches(4.5))
        text_frame = textbox.text_frame
        text_frame.clear()
        return text_frame

    def _append_text(self, text_frame, content: str) -> None:
        """Append content to the text frame, starting a new paragraph when needed."""
        if not text_frame.text:
            text_frame.text = content
        else:
            paragraph = text_frame.add_paragraph()
            paragraph.text = content

    def _clean_content(self, content: str) -> str:
        """Strip simple HTML tags and entities from the provided content."""
        import re

        cleaned = re.sub(r"<[^>]+>", "", content)
        cleaned = cleaned.replace("&amp;", "&")
        cleaned = cleaned.replace("&lt;", "<")
        cleaned = cleaned.replace("&gt;", ">")
        cleaned = cleaned.replace("&quot;", '"')
        return cleaned.strip()
