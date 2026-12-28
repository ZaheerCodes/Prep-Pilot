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


    def test_upload_checks_and_retry_in_place(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Datesheet").click().run()
        self.assertTrue(app.button(key="extract").disabled)
        app.file_uploader(key="datesheet:None:0:0:datesheet:0").upload(
            "datesheet.pdf", (CASE / "files/datesheet.pdf").read_bytes(), "application/pdf").run()
        app.button(key="datesheet:None:0:0:preview:datesheet").click().run()
        self.assertIn("datesheet.pdf", app.subheader.values)
        next(b for b in app.button if b.label == "Close preview").click().run()
        app.button(key="nav_Materials & hours").click().run()
        app.button(key="add_course").click().run()
        self.assertEqual(len(app.text_input), 2)
        app.button(key="materials:None:0:0:remove:1").click().run()
        app.button(key="materials:None:0:0:add_day").click().run()
        app.button(key="materials:None:0:0:add_day").click().run()
        app.date_input[1].set_value(app.date_input[0].value).run()
        app.number_input(key="materials:None:0:0:hours").set_value(3.5).run()
        app.button(key="save_availability").click().run()
        self.assertTrue(any("Choose each override date only once." in item.value for item in app.error))
        app.button(key="materials:None:0:0:drop:1").click().run()
        app.button(key="save_availability").click().run()
        app.text_input(key="materials:None:0:0:name:0").set_value("Operating Systems").run()
        app.file_uploader(key="materials:None:0:0:outline_0:0").upload(
            "broken.pdf", b"bad", "application/pdf").run()
        self.assertTrue(app.session_state.setup_drafts[None].files["outline_0"][0].error)
        app.button(key="nav_Datesheet").click().run()
        self.assertTrue(app.button(key="extract").disabled)
        draft = app.session_state.setup_drafts[None]
        self.assertIn("Operating Systems", draft.files["datesheet"][0].text)
        self.assertEqual(draft.saved_availability[0], 3.5)
        app.button(key="nav_Materials & hours").click().run()
        app.file_uploader(key="materials:None:0:0:outline_0:0").upload(
            "os-outline.pdf", (CASE / "files/os-outline.pdf").read_bytes(), "application/pdf").run()
        with patch("preppilot.ui.setup.read_text", side_effect=AssertionError("Original file reprocessed")):
            app.button(key="nav_Datesheet").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.button(key="extract").disabled)

    def test_uploaded_case_to_edited_hours(self):
        from preppilot.plans import Plans
        from preppilot.storage import Store
        from os import environ

        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.session_state.setup_drafts[None].day = date(2027, 1, 7)
        app.button(key="nav_Materials & hours").click().run()
        app.button(key="add_course").click().run()
        case = load_case(CASE)
        app.number_input(key="materials:None:0:0:hours").set_value(case.usual_hours).run()
        app.button(key="save_availability").click().run()
        for i, course in enumerate(case.courses):
            app.text_input(key=f"materials:None:0:0:name:{i}").set_value(course.name).run()
            app.file_uploader(key=f"materials:None:0:0:outline_{i}:0").upload(
                course.outline.name, course.outline.content, "application/pdf").run()
            for paper in course.past_papers:
                app.file_uploader(key=f"materials:None:0:0:papers_{i}:0").upload(
                    paper.name, paper.content, "application/pdf").run()
        app.button(key="nav_Datesheet").click().run()
        app.file_uploader(key="datesheet:None:0:0:datesheet:0").upload(
            case.datesheet.name, case.datesheet.content, "application/pdf").run()
        record = json.loads((ROOT / "examples/TC001-run.json").read_text())
        with patch("preppilot.ui.setup.Gemini", return_value=lambda _: record["raw_responses"][0]):
            app.button(key="extract").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.button(key="open_topics").disabled)
        app.button(key="save_exams").click().run()
        app.button(key="open_topics").click().run()

        def fill_ratings(frame, **kwargs):
            return frame.assign(rating=3, hours_override=1.5)

        with patch("preppilot.ui.reader.st.data_editor", side_effect=fill_ratings):
            app.button(key="verify").click().run()
        self.assertFalse(app.exception)
        key = app.session_state.workspace
        app.button(key="nav_Materials & hours").click().run()
        app.number_input(key=f"materials:{key}:0:0:hours").set_value(5.0).run()
        app.button(key="save_availability").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state.workspace, key)
        plans = Plans(Store(Path(environ["PREPPILOT_DB"])))
        revision, work = plans.inputs(key, None, plans.store.load(key))
        self.assertEqual(revision, 1)
        self.assertEqual(work.usual_hours, 5.0)
        self.assertEqual(work.ranking[0].hours, 1.5)
        reopened = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        reopened.button(key="nav_Datesheet").click().run()
        self.assertTrue(any(b.label == "Preview text" for b in reopened.button))
