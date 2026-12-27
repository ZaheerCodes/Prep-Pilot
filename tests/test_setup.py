from datetime import date
from pathlib import Path
import unittest

from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from preppilot.research import load_case
from preppilot.setup import Document, Setup

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "docs/research/TC001"


class SetupTests(unittest.TestCase):
    def test_research_case(self):
        setup = load_case(CASE)
        self.assertEqual(setup.hours_on(date(2027, 1, 7)), 4)
        self.assertEqual(setup.hours_on(date(2027, 1, 8)), 0)
        self.assertEqual(setup.hours_on(date(2027, 1, 10)), 5.5)
        self.assertEqual(len(setup.courses[0].past_papers), 1)
        self.assertFalse(setup.courses[1].past_papers)

    def test_validation(self):
        data = load_case(CASE).model_dump()
        course = data["courses"][0]
        for change in [dict(usual_hours=-1), dict(overrides={"2027-01-08": 25}),
                       dict(courses=[]), dict(courses=[course, course]), dict(datesheet=None)]:
            with self.subTest(fields=list(change)), self.assertRaises(ValidationError):
                Setup.model_validate(data | change)
        for name, content in [("empty.pdf", b""), ("wrong.txt", b"text")]:
            with self.assertRaises(ValidationError):
                Document(name=name, content=content)

    def test_upload_flow(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()

        def click(label):
            next(b for b in app.button if b.label == label).click().run()
            self.assertFalse(app.exception)

        click("Read my files")
        self.assertEqual(len(app.error), 4)
        click("Add course")
        self.assertEqual(len(app.text_input), 2)
        click("Remove")
        click("Add date")
        click("Add date")
        app.date_input[1].set_value(app.date_input[0].value)
        click("Read my files")
        self.assertIn("Choose each date only once.", app.error.values)
        click("Remove date")
        app.text_input[0].set_value("Operating Systems")
        app.number_input[0].set_value(3.5)
        for key, filename in [("datesheet", "datesheet.pdf"), ("outline_1", "os-outline.pdf")]:
            file = CASE / "files" / filename
            app.file_uploader(key=key).upload(filename, file.read_bytes(), "application/pdf")
        click("Read my files")
        self.assertFalse(app.error)
        self.assertIn("Paging", app.session_state.flow.sources[1].text)
        self.assertEqual(app.session_state.flow.setup.usual_hours, 3.5)
        self.assertEqual(app.session_state.flow.setup.courses[0].name, "Operating Systems")
