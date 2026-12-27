"""Read uploads locally and keep document boundaries and course tags intact."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Literal

import pymupdf
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from preppilot.models import Record
from preppilot.setup import Document, Setup


class SourceText(Record):
    name: str
    role: Literal["datesheet", "outline", "past_paper"]
    course: str | None
    text: str


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr import RapidOCR
    return RapidOCR()


def _ocr(image: bytes) -> str:
    result = _ocr_engine()(image)
    return "\n".join(result.txts or ())


def _pdf_text(content: bytes) -> str:
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("Upload a PDF without password protection.")
        pages = []
        for page in pdf:
            text = page.get_text(sort=True).strip()
            # A single PDF may contain both selectable text and scanned pages.
            if not text or any(
                pymupdf.Rect(image["bbox"]).get_area() > page.rect.get_area() * 0.5
                for image in page.get_image_info()
            ):
                scan = _ocr(page.get_pixmap(dpi=180).tobytes("png"))
                text = scan or text
            if text:
                pages.append(f"Page {page.number + 1}\n{text}")
        return "\n\n".join(pages)


def _shapes(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shapes(shape.shapes)
        elif shape.has_table:
            for row in shape.table.rows:
                yield " | ".join(cell.text for cell in row.cells)
        elif shape.has_text_frame:
            yield shape.text
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            yield _ocr(shape.image.blob)


def _slides_text(content: bytes) -> str:
    pages = []
    for number, slide in enumerate(Presentation(BytesIO(content)).slides, 1):
        text = "\n".join(_shapes(slide.shapes)).strip()
        if text:
            pages.append(f"Slide {number}\n{text}")
    return "\n\n".join(pages)


def read_text(file: Document) -> str:
    extension = Path(file.name).suffix.lower()
    try:
        if extension == ".pdf":
            text = _pdf_text(file.content)
        elif extension == ".pptx":
            text = _slides_text(file.content)
        else:
            text = _ocr(file.content)
    except Exception as exc:
        raise ValueError(
            f"Could not read {file.name}. Check the format, password protection and OCR installation."
        ) from exc
    if not text.strip():
        raise ValueError(f"No readable text in {file.name}. Upload a clearer copy.")
    return text.strip()


def extract_sources(setup: Setup) -> list[SourceText]:
    sources = [SourceText(name=setup.datesheet.name, role="datesheet",
                          course=None, text=read_text(setup.datesheet))]
    for course in setup.courses:
        sources.append(SourceText(name=course.outline.name, role="outline",
                                  course=course.name, text=read_text(course.outline)))
        for paper in course.past_papers:
            sources.append(SourceText(name=paper.name, role="past_paper",
                                      course=course.name, text=read_text(paper)))
    return sources
