from tempfile import TemporaryDirectory
import json
from datetime import date
from unittest.mock import patch
from pathlib import Path
import unittest

from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from preppilot.research import load_case
from preppilot.setup import Document, Setup

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "docs/research/TC001"


class SetupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", PREPPILOT_DB=str(Path(directory.name) / "test.sqlite"))
        env.start()
        self.addCleanup(env.stop)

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

    @patch("preppilot.ui.setup.date")
    def test_uploaded_case_to_edited_hours(self, clock):
        clock.today.return_value = date(2027, 1, 7)
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        next(b for b in app.button if b.label == "Add course").click().run()
        case = load_case(CASE)
        app.number_input[0].set_value(case.usual_hours)
        files = {"datesheet": case.datesheet}
        for i, course in enumerate(case.courses):
            app.text_input[i].set_value(course.name)
            files[f"outline_{i}"] = course.outline
            if course.past_papers:
                files[f"papers_{i}"] = course.past_papers[0]
        for key, file in files.items():
            app.file_uploader(key=key).upload(file.name, file.content, "application/pdf")
        next(b for b in app.button if b.label == "Read my files").click().run()
        record = json.loads((ROOT / "examples/TC001-run.json").read_text())

        def fill_ratings(frame, **kwargs):
            frame["rating"] = 3
            return frame

        with patch("preppilot.ui.reader.Gemini", return_value=lambda _: record["raw_responses"][0]), \
             patch("preppilot.ui.reader.st.data_editor", side_effect=fill_ratings):
            next(b for b in app.button if "with Gemini" in b.label).click().run()
            app.button(key="verify").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.session_state.flow.ranking), 5)
            app.number_input(key="estimate_0").set_value(1.5)
            next(b for b in app.button if b.label == "Save study hours").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state.flow.ranking[0].hours, 1.5)
            app.number_input[0].set_value(5.0).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state.flow.setup.usual_hours, 5.0)
            self.assertEqual(app.session_state.flow.ranking[0].hours, 1.5)
            app.text_input[0].set_value("Different course").run()
            self.assertNotIn("flow", app.session_state)
