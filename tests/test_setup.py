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


    def test_course_hours_round_up(self):
        from preppilot.agents.reader import ExtractedTopic
        from preppilot.ui.courses import edit_topic
        from preppilot.ui.setup import CourseTopics, SetupDraft

        for entered, expected in [(0, .5), (.1, .5), (.5, .5), (1, 1), (1.01, 1.5),
                                  (2.2, 2.5), (2.5, 2.5), (2.51, 3), (None, None)]:
            with self.subTest(entered=entered):
                reading = CourseTopics(extracted=(ExtractedTopic(name="Topic", marks=None),))
                draft = SetupDraft(course_topics={0: reading})
                edit_topic(draft, 0, None, dict(index=0, revision=0, field="hours_override", value=entered))
                self.assertEqual(draft.rated_topics(0)[0].hours_override, expected)

    def test_active_topic_changes_are_staged(self):
        import os
        from preppilot.plans import Plans
        from preppilot.storage import Store
        from preppilot.workflow.planning import generate_plan
        from tests.test_planning import feasible, valid
        from tests.test_ui import trigger_board

        store = Store(Path(os.environ["PREPPILOT_DB"]))
        work = feasible()
        key = store.save(work)
        plans = Plans(store)
        version = plans.save(key, generate_plan(work, lambda _: valid().model_dump_json()))
        plans.decide(key, version, True)
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Courses").click().run()

        def board():
            self.assertFalse(app.exception)
            return json.loads(app.get("bidi_component")[0].proto.json)

        def edit(field, value):
            course = next(c for c in board()["courses"] if c["name"] == "Operating Systems")
            trigger_board(app, "event", dict(action="topic", course=course["id"], index=0,
                                             revision=course["revision"], field=field, value=value))

        edit("hours_override", 2.2)
        self.assertEqual(len(board()["changes"]), 1)
        edit("rating", 5)
        self.assertEqual(len(board()["changes"]), 2)
        edit("quiz_score", 72)
        self.assertEqual(len(board()["changes"]), 3)
        edit("marks", 99)
        self.assertIn("read-only", board()["error"])
        self.assertEqual(len(board()["changes"]), 3)
        self.assertEqual(plans.active_work(key), work)
        staged = plans.inputs(key, plans.current(key), work)[1]
        topic = staged.verified.courses[0].topics[0]
        self.assertEqual((topic.hours_override, topic.rating, topic.quiz_score), (2.5, 5, 72))
        self.assertEqual(topic.marks, work.verified.courses[0].topics[0].marks)
        trigger_board(app, "event", {"decision": "discard"})
        self.assertFalse(board()["changes"])

    def test_course_cards_extract_and_edit_topics_before_datesheet(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Courses").click().run()
        self.assertTrue(any("No courses yet" in item.value for item in app.get("html")))
        self.assertFalse(app.number_input)
        app.button(key="add_course").click().run()
        app.text_input(key="courses:None:0:0:name:0").set_value("Operating Systems").run()
        app.button(key="add_course").click().run()
        self.assertEqual([widget.value for widget in app.text_input], [""])
        app.button(key="courses:None:0:0:remove:1").click().run()
        self.assertIn("Operating Systems", app.subheader.values)
        with patch("preppilot.ui.courses.Gemini") as model:
            app.file_uploader(key="courses:None:0:0:outline_0:0").upload(
                "broken.pdf", b"bad", "application/pdf").run()
            model.assert_not_called()
        reply = '{"topics":[{"name":"Deadlocks","marks":null}],"warnings":[]}'
        with patch("preppilot.ui.courses.Gemini", return_value=lambda _: reply) as model:
            app.file_uploader(key="courses:None:0:0:outline_0:0").upload(
                "os-outline.pdf", (CASE / "files/os-outline.pdf").read_bytes(), "application/pdf").run()
            model.assert_called_once()
        self.assertFalse(app.exception)
        self.assertTrue(any(expander.label == "Topics (1)" for expander in app.expander))
        app.session_state["courses:None:0:0:expanded:0"] = True
        app.run()
        editor = app.data_editor[0]
        app.session_state[editor.key] = {
            "edited_rows": {0: {"Topic": "Deadlock avoidance"}}, "added_rows": [], "deleted_rows": [],
        }
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.data_editor[0].value["Topic"].tolist(), ["Deadlock avoidance"])

    def test_confirmed_short_exam_name_and_saved_hours(self):
        from os import environ

        from preppilot.plans import Plans
        from preppilot.storage import Store

        scheduler = patch("preppilot.ui.planning.Gemini", side_effect=RuntimeError("Scheduler fixture"))
        scheduler.start()
        self.addCleanup(scheduler.stop)
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        case = load_case(CASE)
        draft = app.session_state.setup_drafts[None]
        draft.day = case.as_of
        draft.saved_availability = (3.5, case.overrides)
        app.button(key="nav_Datesheet").click().run()
        exam_rows = dict(courses=[
            dict(name="Operating Systems", exam_date="2027-01-12", exam_time="09:00"),
            dict(name="Database", exam_date="2027-01-15", exam_time=None),
        ], warnings=[])
        with patch("preppilot.ui.datesheet.Gemini", return_value=lambda _: json.dumps(exam_rows)):
            app.file_uploader(key="datesheet:None:upload:0").upload(
                case.datesheet.name, case.datesheet.content, "application/pdf").run()
        self.assertTrue(any("Database" in item.value for item in app.get("html")))
        app.button(key="nav_Courses").click().run()
        record = json.loads((ROOT / "examples/TC001-run.json").read_text())
        replies = {row["name"]: json.dumps(dict(topics=row["topics"], warnings=[]))
                   for row in json.loads(record["raw_responses"][0])["courses"]}
        for i, course in enumerate(case.courses):
            app.button(key="add_course").click().run()
            app.text_input(key=f"courses:None:0:0:name:{i}").set_value(course.name).run()
            with patch("preppilot.ui.courses.Gemini", return_value=lambda _: replies[course.name]):
                app.file_uploader(key=f"courses:None:0:0:outline_{i}:0").upload(
                    course.outline.name, course.outline.content, "application/pdf").run()
                for paper in course.past_papers:
                    app.file_uploader(key=f"courses:None:0:0:papers_{i}:0").upload(
                        paper.name, paper.content, "application/pdf").run()
        app.button(key="nav_Datesheet").click().run()
        match = app.selectbox(key="datesheet:None:match:Database Systems")
        self.assertTrue(any("Database /" in option and "suggested" in option for option in match.options))
        match.select_index(1).run()
        self.assertEqual(app.data_editor[0].value["Course"].tolist(), ["Operating Systems", "Database Systems"])
        app.button(key="nav_Topics").click().run()
        self.assertFalse(app.button(key="verify").disabled)

        def fill_ratings(frame, **kwargs):
            return frame.assign(rating=3, hours_override=1.5)

        with patch("preppilot.ui.reader.st.data_editor", side_effect=fill_ratings):
            app.button(key="verify").click().run()
        self.assertFalse(app.exception)
        key = app.session_state.workspace
        plans = Plans(Store(Path(environ["PREPPILOT_DB"])))
        work = plans.store.load(key)
        self.assertEqual(work.usual_hours, 3.5)
        self.assertEqual(work.overrides, case.overrides)
        self.assertEqual(work.ranking[0].hours, 1.5)
        self.assertEqual(work.verified.courses[1].name, "Database Systems")
        self.assertEqual(work.verified.courses[1].exam_date, date(2027, 1, 15))
        self.assertEqual(work.exam_links["Database Systems"].name, "Database")
        app.button(key="nav_Courses").click().run()
        self.assertFalse(app.number_input)

    def test_saved_datesheet_replacement_and_clear(self):
        from os import environ

        from preppilot.plans import Plans
        from preppilot.storage import Store
        from preppilot.workflow.planning import generate_plan
        from tests.test_planning import feasible, valid

        class StudyDay(date):
            @classmethod
            def today(cls):
                return date(2027, 1, 7)

        store = Store(Path(environ["PREPPILOT_DB"]))
        plans = Plans(store)
        original = feasible()
        key = store.save(original)
        first = plans.save(key, generate_plan(original, lambda _: valid().model_dump_json()))
        plans.decide(key, first, True)
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Datesheet").click().run()
        with patch("preppilot.ui.datesheet.Gemini") as model:
            app.file_uploader(key=f"datesheet:{key}:upload:0").upload(
                "unreadable.pdf", b"invalid", "application/pdf").run()
            model.assert_not_called()
        self.assertEqual(plans.inputs(key, plans.current(key), original), (0, original))
        self.assertNotIn("unreadable.pdf", app.subheader.values)
        app.button(key="datesheet_preview_button").click().run()
        self.assertIn("unreadable.pdf", app.subheader.values)
        self.assertTrue(any("Unreadable" in item.value for item in app.get("html")))
        app.run()

        reply = json.dumps({"courses": [
            {"name": "Operating Systems", "exam_date": "2027-01-14", "exam_time": "09:00"},
            {"name": "Database Systems", "exam_date": "2027-01-15", "exam_time": None},
        ], "warnings": []})
        with patch("preppilot.ui.datesheet.Gemini", return_value=lambda _: reply) as model:
            app.file_uploader(key=f"datesheet:{key}:upload:1").upload(
                "revised-exams.pdf", (CASE / "files/datesheet.pdf").read_bytes(), "application/pdf").run()
            model.assert_called_once()
        revision, staged = plans.inputs(key, plans.current(key), original)
        self.assertEqual(revision, 1)
        self.assertEqual(staged.datesheet.name, "revised-exams.pdf")
        self.assertEqual(staged.verified.courses[0].exam_date, date(2027, 1, 14))
        self.assertEqual(staged.verified.courses[0].topics, original.verified.courses[0].topics)
        self.assertEqual(plans.active_work(key), original)
        app.button(key="schedule_update_open").click().run()
        self.assertTrue(any("Datesheet file" in item.value and "Replaced" in item.value for item in app.get("html")))
        with (
            patch("preppilot.ui.planning.Gemini", return_value=lambda _: valid().model_dump_json()),
            patch("preppilot.ui.planning.date", StudyDay),
        ):
            app.button(key="schedule_update_apply").click().run()
        self.assertFalse(app.exception)
        active = plans.active_work(key)
        self.assertEqual(active.datesheet, staged.datesheet)
        self.assertFalse(any(button.key == "schedule_update_open" for button in app.button))

        previous = plans.current(key)
        session = previous.proposal.final.draft.sessions[0]
        plans.mark(previous.id, session, "Studied", session.day)
        app.button(key="datesheet_clear").click().run()
        _, cleared = plans.inputs(key, None, store.load(key))
        self.assertIsNone(cleared.datesheet)
        self.assertEqual(cleared.exam_details, {})
        self.assertFalse(app.dataframe)
        self.assertTrue(any("No exam details" in item.value for item in app.get("html")))
        self.assertTrue(app.button(key="datesheet_preview_button").disabled)
        self.assertIsNone(plans.current(key))
        self.assertEqual(plans.history(key)[0].status, "cleared")
        self.assertEqual(plans.progress(previous.id), {session: "Studied"})

        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        self.assertFalse(app.dataframe)
        self.assertFalse(app.button_group)
        self.assertTrue(any("No active schedule" in item.value for item in app.get("html")))
        app.button(key="nav_Datesheet").click().run()
        fresh_dates = reply.replace("2027-01-14", "2027-01-12")
        with (
            patch("preppilot.ui.datesheet.Gemini", return_value=lambda _: fresh_dates),
            patch("preppilot.ui.datesheet.date", StudyDay),
            patch("preppilot.ui.planning.Gemini", return_value=lambda _: valid().model_dump_json()),
        ):
            app.file_uploader[0].upload(
                "new-exams.pdf", (CASE / "files/datesheet.pdf").read_bytes(), "application/pdf").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state.page, "Schedule")
        self.assertIsNotNone(plans.current(key))
        self.assertEqual(plans.active_work(key).datesheet.name, "new-exams.pdf")
        self.assertEqual(plans.progress(plans.current(key).id), {})

    def test_active_course_and_topic_renames_and_removal_keep_checkins(self):
        from os import environ

        from preppilot.agents.scheduler import Draft, topics
        from preppilot.plans import Plans
        from preppilot.storage import Store
        from preppilot.workflow.planning import generate_plan
        from tests.test_planning import feasible, valid

        class StudyDay(date):
            @classmethod
            def today(cls):
                return date(2027, 1, 7)

        plans = Plans(Store(Path(environ["PREPPILOT_DB"])))
        work = feasible()
        key = plans.store.save(work)
        first = plans.save(key, generate_plan(work, lambda _: valid().model_dump_json()))
        plans.decide(key, first, True)
        done = valid().sessions[0]
        old_topic = topics(work)[done.task]
        plans.mark(first, done, "Studied", done.day)
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Courses").click().run()
        course_index = next(i for i, course in enumerate(work.verified.courses) if course.name == old_topic.course)
        app.button(key=f"courses:{key}:{first}:0:edit:{course_index}").click().run()
        app.text_input(key=f"courses:{key}:{first}:0:name:{course_index}").set_value("Renamed course").run()
        app.session_state[f"courses:{key}:{first}:1:expanded:{course_index}"] = True
        app.run()
        editor = app.data_editor[0]
        row = editor.value["Topic"].tolist().index(old_topic.topic)
        app.session_state[editor.key] = {
            "edited_rows": {row: {"Topic": "Renamed topic"}}, "added_rows": [], "deleted_rows": [],
        }
        app.run()
        self.assertFalse(app.exception)
        revision, staged = plans.inputs(key, plans.current(key), work)
        self.assertEqual(revision, 2)
        self.assertEqual(topics(staged)[done.task].topic, "Renamed topic")
        self.assertEqual(topics(staged)[done.task].course, "Renamed course")
        self.assertEqual(plans.active_work(key), work)
        app.button(key="schedule_update_open").click().run()
        self.assertTrue(any("Renamed topic" in item.value for item in app.get("html")))
        remaining = Draft(sessions=tuple(session for session in valid().sessions if session != done))
        with (patch("preppilot.ui.planning.Gemini", return_value=lambda _: remaining.model_dump_json()),
              patch("preppilot.ui.planning.date", StudyDay)):
            app.button(key="schedule_update_apply").click().run()
        self.assertFalse(app.exception)
        renamed = plans.current(key).id
        self.assertNotEqual(first, renamed)
        self.assertEqual(plans.progress(renamed), {done: "Studied"})
        app.button(key=f"courses:{key}:{renamed}:0:remove:{course_index}").click().run()
        self.assertEqual(plans.current(key).id, renamed)
        app.button(key="schedule_update_open").click().run()
        active_work = plans.active_work(key)
        ids = active_work.resolved_task_ids()
        removed = {ids.courses["Renamed course"], *ids.topics["Renamed course"].values()}
        remaining = Draft(sessions=tuple(session for session in valid().sessions if session.task not in removed))
        with (patch("preppilot.ui.planning.Gemini", return_value=lambda _: remaining.model_dump_json()),
              patch("preppilot.ui.planning.date", StudyDay)):
            app.button(key="schedule_update_apply").click().run()
        self.assertFalse(app.exception)
        self.assertNotEqual(plans.current(key).id, renamed)
        self.assertEqual(plans.progress(renamed), {done: "Studied"})
        self.assertEqual(plans.progress(plans.current(key).id), {})
        self.assertEqual(len(plans.active_work(key).course_entries), 1)
        remove = next(button for button in app.button if ":remove:" in (button.key or ""))
        remove.click().run()
        app.button(key="schedule_update_open").click().run()
        with patch("preppilot.ui.planning.Gemini") as scheduler:
            app.button(key="schedule_update_apply").click().run()
        scheduler.assert_not_called()
        self.assertFalse(app.exception)
        self.assertIsNone(plans.current(key))
        self.assertTrue(any("No courses yet" in item.value for item in app.get("html")))

    def test_active_course_requires_exam_and_topic_rating_before_update(self):
        from os import environ

        from preppilot.plans import Plans
        from preppilot.storage import Store
        from preppilot.workflow.planning import generate_plan
        from tests.test_planning import feasible, valid

        plans = Plans(Store(Path(environ["PREPPILOT_DB"])))
        work = feasible()
        key = plans.store.save(work)
        first = plans.save(key, generate_plan(work, lambda _: valid().model_dump_json()))
        plans.decide(key, first, True)
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Courses").click().run()
        app.button(key="add_course").click().run()
        app.text_input(key=f"courses:{key}:{first}:0:name:2").set_value("Networks").run()
        reply = '{"topics":[{"name":"Routing","marks":null}],"warnings":[]}'
        with patch("preppilot.ui.courses.Gemini", return_value=lambda _: reply):
            app.file_uploader(key=f"courses:{key}:{first}:1:outline_2:0").upload(
                "networks.pdf", (CASE / "files/os-outline.pdf").read_bytes(), "application/pdf").run()
        app.button(key="schedule_update_open").click().run()
        self.assertTrue(app.button(key="schedule_update_apply").disabled)
        app.button(key="nav_Datesheet").click().run()
        editor = app.data_editor[0]
        app.session_state[editor.key] = {
            "edited_rows": {2: {"Exam date": "2027-01-18"}}, "added_rows": [], "deleted_rows": [],
        }
        app.run()
        app.button(key="nav_Topics").click().run()
        editor = app.data_editor[0]
        row = editor.value["name"].tolist().index("Routing")
        app.session_state[editor.key] = {
            "edited_rows": {row: {"rating": 3}}, "added_rows": [], "deleted_rows": [],
        }
        app.button(key="verify").click().run()
        self.assertFalse(app.exception)
        _, staged = plans.inputs(key, plans.current(key), work)
        self.assertIsNone(staged.pending_courses)
        self.assertEqual(staged.course_entries[-1].exam_date, date(2027, 1, 18))
        self.assertEqual(staged.course_entries[-1].topics[0].rating, 3)
        app.button(key="schedule_update_open").click().run()
        self.assertFalse(app.button(key="schedule_update_apply").disabled)
        app.button(key="schedule_update_discard").click().run()
        app.button(key="nav_Courses").click().run()
        self.assertNotIn("Networks", app.subheader.values)
        self.assertEqual(plans.current(key).id, first)
