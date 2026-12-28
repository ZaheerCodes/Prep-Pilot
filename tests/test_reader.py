from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from pydantic import ValidationError

from preppilot.agents.reader import ExtractedExam, read_course_materials, read_documents
from preppilot.research import load_case
from preppilot.workflow.coordinator import Coordinator
from preppilot.workflow.exam_matching import match_exams
from preppilot.services.documents import extract_sources
from preppilot.ui.setup import SetupDraft


class ReaderTests(unittest.TestCase):
    def setUpDatabase(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", PREPPILOT_DB=str(Path(directory.name) / "test.sqlite"))
        env.start()
        self.addCleanup(env.stop)

    def setUp(self):
        self.setUpDatabase()
        case = load_case(Path(__file__).resolve().parents[1] / "docs/research/TC001")
        self.sources = extract_sources(case)
        self.reply = """{"courses":[
          {"name":"Operating Systems","exam_date":"2027-01-12","exam_time":"09:00",
           "topics":[{"name":"Deadlocks","marks":30}]},
          {"name":"Database Systems","exam_date":null,"exam_time":null,"topics":[]}
        ],"warnings":["Confirm Database Systems exam date"]}"""

    def test_extract_with_missing_fields(self):
        generate = Mock(return_value=self.reply)
        draft = read_documents(self.sources, generate)
        self.assertEqual(draft.courses[0].exam_time.hour, 9)
        self.assertIsNone(draft.courses[1].exam_date)
        prompt = generate.call_args.args[0]
        self.assertIn("20 marks", prompt)
        self.assertNotIn("quiz_score", prompt)
        self.assertNotIn("usual_hours", prompt)

    def test_bad_course_tag(self):
        with self.assertRaisesRegex(ValueError, "course names"):
            read_documents(self.sources, lambda _: self.reply.replace("Operating Systems", "OS"))

    def test_invalid_output(self):
        for reply in ["invalid json", self.reply.replace(":30", ":-1"),
                      self.reply.replace('"marks":30', '"marks":30,"rating":4')]:
            with self.assertRaises(ValidationError):
                read_documents(self.sources, lambda _: reply)

    def test_no_paper_means_unknown_marks(self):
        reply = self.reply.replace('"topics":[]', '"topics":[{"name":"SQL","marks":0}]')
        draft = read_documents(self.sources, lambda _: reply)
        self.assertIsNone(draft.courses[1].topics[0].marks)

    def test_outline_can_be_read_without_datesheet(self):
        outline = next(source for source in self.sources if source.role == "outline")
        generate = Mock(return_value='{"topics":[{"name":"Deadlocks","marks":0}],"warnings":[]}')
        result = read_course_materials(outline, (), generate)
        self.assertEqual(result.topics[0].name, "Deadlocks")
        self.assertIsNone(result.topics[0].marks)
        self.assertNotIn("datesheet", generate.call_args.args[0].casefold())

    def test_review_screen_and_missing_rating(self):
        root = Path(__file__).resolve().parents[1]
        app = AppTest.from_file(str(root / "app.py"), default_timeout=15)

        flow = Coordinator(load_case(root / "docs/research/TC001"))
        flow.extract(lambda _: self.reply)
        draft = SetupDraft(day=flow.setup.as_of, flow=flow,
                           saved_availability=(flow.setup.usual_hours, flow.setup.overrides),
                           exams={"Operating Systems": (flow.setup.as_of, None),
                                  "Database Systems": (flow.setup.as_of, None)}, exams_confirmed=True)
        app.session_state.setup_drafts = {None: draft}
        app.run()
        app.button(key="nav_Topics").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.dataframe), 1)
        app.button(key="verify").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.error)


class ExamMatchingTests(unittest.TestCase):
    def test_short_names_and_ambiguous_matches(self):
        database = ExtractedExam(name="Database", exam_date=date(2027, 1, 15), exam_time=None)
        os = ExtractedExam(name="OPERATING-SYSTEMS", exam_date=date(2027, 1, 12), exam_time=None)
        courses = ("Database Systems", "Operating Systems")
        result = match_exams(courses, (database, os))
        self.assertEqual(result.linked, {"Operating Systems": os})
        self.assertEqual(result.suggestions, {"Database Systems": database})
        ambiguous = match_exams((*courses, "Database Administration"), (database, os))
        self.assertEqual(ambiguous.suggestions, {})
        confirmed = match_exams(courses, (database, os), {"Database Systems": database})
        self.assertEqual(confirmed.linked, {"Operating Systems": os, "Database Systems": database})
