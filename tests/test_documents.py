from io import BytesIO
from pathlib import Path
import unittest

import pymupdf
from pptx import Presentation
from pptx.util import Inches

from preppilot.research import load_case
from preppilot.services.documents import extract_sources, read_text
from preppilot.setup import Document


class DocumentTests(unittest.TestCase):
    def test_real_case_sources(self):
        case = load_case(Path(__file__).resolve().parents[1] / "docs/research/TC001")
        sources = extract_sources(case)
        self.assertEqual([s.role for s in sources], ["datesheet", "outline", "past_paper", "outline"])
        self.assertIn("12 January 2027", sources[0].text)
        self.assertIn("Paging", sources[1].text)
        self.assertIn("20 marks", sources[2].text)
        self.assertEqual(sources[3].course, "Database Systems")
        self.assertNotIn("quiz_score", sources[1].text)

    def test_slide_table(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = "Exam dates"
        table = slide.shapes.add_table(1, 2, 0, 0, Inches(8), Inches(1)).table
        table.cell(0, 0).text = "Operating Systems"
        table.cell(0, 1).text = "12 Jan"
        output = BytesIO()
        deck.save(output)
        text = read_text(Document(name="dates.PPTX", content=output.getvalue()))
        self.assertIn("Exam dates", text)
        self.assertIn("Operating Systems | 12 Jan", text)

    def test_corrupt_input(self):
        with self.assertRaisesRegex(ValueError, "broken.pptx"):
            read_text(Document(name="broken.pptx", content=b"bad data"))

    def test_image_and_mixed_pdf(self):
        with pymupdf.open() as source:
            page = source.new_page(width=420, height=140)
            page.insert_text((35, 80), "DATABASE SYSTEMS", fontsize=30)
            image = page.get_pixmap(dpi=160).tobytes("png")
        text = read_text(Document(name="scan.png", content=image))
        self.assertIn("DATABASE", text.upper())
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50, 50), "First page")
            page = pdf.new_page(width=420, height=140)
            page.insert_image(page.rect, stream=image)
            text = read_text(Document(name="mixed.pdf", content=pdf.tobytes()))
        self.assertIn("First page", text)
        self.assertIn("DATABASE", text.upper())
