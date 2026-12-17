"""Deterministic text extraction from supported resume file formats."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Literal

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from pypdf import PdfReader


FileFormat = Literal["pdf", "docx"]


class ResumeExtractionError(ValueError):
    """Raised when a supported resume file cannot be read safely."""


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    file_format: FileFormat
    page_or_block_count: int
    warnings: tuple[str, ...] = ()


def _extract_pdf(content: bytes) -> ExtractionResult:
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            try:
                unlocked = reader.decrypt("")
            except Exception as exc:
                raise ResumeExtractionError("Encrypted PDF cannot be read without a password") from exc
            if not unlocked:
                raise ResumeExtractionError("Encrypted PDF cannot be read without a password")
        pages: list[str] = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
    except ResumeExtractionError:
        raise
    except Exception as exc:
        raise ResumeExtractionError("PDF content could not be extracted") from exc

    text = "\n\n".join(page for page in pages if page.strip())
    warnings = () if text.strip() else ("No selectable text was found; this PDF may be scanned or image-only.",)
    return ExtractionResult(text=text, file_format="pdf", page_or_block_count=len(pages), warnings=warnings)


def _extract_docx(content: bytes) -> ExtractionResult:
    try:
        document = Document(BytesIO(content))
        blocks: list[str] = []
        body = document.element.body
        for element in body.iterchildren():
            if isinstance(element, CT_P):
                value = Paragraph(element, document).text
                if value.strip():
                    blocks.append(value)
            elif isinstance(element, CT_Tbl):
                table = Table(element, document)
                for row in table.rows:
                    cells = [cell.text for cell in row.cells]
                    value = " | ".join(cell for cell in cells if cell.strip())
                    if value.strip():
                        blocks.append(value)
    except Exception as exc:
        raise ResumeExtractionError("DOCX content could not be extracted") from exc

    text = "\n".join(blocks)
    warnings = () if text.strip() else ("No readable text was found in this DOCX file.",)
    return ExtractionResult(text=text, file_format="docx", page_or_block_count=len(blocks), warnings=warnings)


def extract_resume_text(content: bytes, file_format: FileFormat) -> ExtractionResult:
    """Extract source text without editing or re-encoding the original file."""
    if not content:
        raise ResumeExtractionError("Resume file is empty")
    if file_format == "pdf":
        return _extract_pdf(content)
    if file_format == "docx":
        return _extract_docx(content)
    raise ResumeExtractionError("Unsupported resume format")
