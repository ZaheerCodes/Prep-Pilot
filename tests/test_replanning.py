from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from streamlit.testing.v1 import AppTest
import unittest

from preppilot.agents.scheduler import Draft
from preppilot.plans import Plans
from preppilot.storage import Store
from preppilot.workflow.planning import generate_plan
from preppilot.workflow.replanning import prepare_change
from tests.test_planning import feasible, valid
from tests.test_ui import trigger_board


class StudyDay(date):
    @classmethod
    def today(cls):
        return date(2027, 1, 9)


class ReplanTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.plans = Plans(Store(Path(tmp.name) / "test.sqlite"))
        self.work = feasible()
        self.key = self.plans.store.save(self.work)
        self.base = self.plans.save(self.key, generate_plan(self.work, lambda _: valid().model_dump_json()))
        self.plans.decide(self.key, self.base, True)
        self.done, self.missed = valid().sessions[:2]
        self.day = date(2027, 1, 9)
        self.plans.mark(self.base, self.done, "Studied", self.day)
        self.plans.mark(self.base, self.missed, "Not studied", self.day)
        self.change = prepare_change(self.base, self.work, self.plans.progress(self.base), self.day,
                                     dates={"Operating Systems": date(2027, 1, 14)},
                                     quizzes={("Operating Systems", "Paging"): 80.0},
                                     hours=6.0, overrides={date(2027, 1, 10): 7.0})

    def rescheduled_sessions(self, days=1, completed=()):
        sessions = []
        for block in valid().sessions[1:]:
            if block in completed:
                continue
            if block.task == self.missed.task:
                block = block.model_copy(update={"day": block.day + timedelta(days=days)})
            sessions.append(block)
        return Draft(sessions=sessions).model_dump_json()

    def replacement(self):
        generate = Mock(return_value=self.rescheduled_sessions())
        # Plain callable, so the logger does not mistake mock attributes for usage.
        result = generate_plan(self.work, lambda prompt: generate(prompt), valid(), change=self.change)
        self.assertTrue(result.final.report.passed, result.final.report.issues)
        self.assertIn("completed_do_not_repeat", generate.call_args.args[0])
        return self.plans.save(self.key, result)

    def test_transfer_only_on_approval(self):
        version = self.replacement()
        self.assertEqual(self.plans.active_work(self.key), self.work)
        self.plans.decide(self.key, version, False)
        self.assertEqual(self.plans.current(self.key).id, self.base)
        version = self.replacement()
        self.plans.decide(self.key, version, True)
        self.assertEqual(self.plans.progress(version), {self.done: "Studied"})
        self.assertEqual(self.plans.active_work(self.key).usual_hours, 6)
        self.assertEqual(self.change.work.ranking[-1].weakness, 3)
        self.assertNotIn(self.missed, self.plans.current(self.key).proposal.final.draft.sessions)

    def test_progress_change_invalidates_proposal(self):
        version = self.replacement()
        self.plans.mark(self.base, self.missed, "Studied", self.day)
        with self.assertRaisesRegex(ValueError, "Progress changed"):
            self.plans.decide(self.key, version, True)

    def test_duplicate_completed_and_missed_blocks_fail(self):
        result = generate_plan(self.work, lambda _: valid().model_dump_json(), change=self.change)
        self.assertFalse(result.final.report.passed)
        self.assertTrue(any("Move missed" in s for s in result.final.report.issues))

    def test_agenda_and_replacement_ui(self):
        root = Path(__file__).resolve().parents[1]

        with patch.dict("os.environ", PREPPILOT_DB=str(self.plans.store.path)), patch(
            "preppilot.ui.planning.date", StudyDay
        ), patch("preppilot.ui.schedule_board.date", StudyDay), patch("preppilot.ui.datesheet.date", StudyDay):
            app = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()

            def board():
                self.assertFalse(app.exception)
                return json.loads(app.get("bidi_component")[0].proto.json)

            self.assertEqual(len(board()["changes"]), 1)
            index = valid().sessions.index(self.missed)
            trigger_board(app, "checkin", {"id": index, "status": "Studied"})
            self.assertEqual(self.plans.progress(self.base)[self.missed], "Studied")
            self.assertEqual(board()["sessions"][index]["status"], "Studied")
            self.assertFalse(board()["changes"])
            trigger_board(app, "checkin", {"id": index, "status": "Not studied"})
            self.assertEqual(self.plans.progress(self.base)[self.missed], "Not studied")

            # A missed session is marked, but the second session today is not.
            other = valid().sessions[2]
            with patch("preppilot.ui.planning.Gemini") as model:
                trigger_board(app, "decision", "apply")
                model.assert_not_called()
                self.assertIn("Mark today", board()["notice"])
                self.assertFalse(board()["busy"])
                self.assertFalse(board()["failure"])
                self.assertEqual(len(board()["changes"]), 1)

            def save_exam_edit():
                trigger_board(app, "event", {"action": "date", "name": "Operating Systems", "value": "2027-01-14"})

            app.button(key="nav_Datesheet").click().run()
            save_exam_edit()
            self.assertFalse(app.exception)
            revision, staged = self.plans.inputs(self.key, self.plans.current(self.key), self.work)
            self.assertEqual(revision, 1)
            self.assertEqual(staged.verified.courses[0].exam_date, date(2027, 1, 14))
            self.assertEqual(self.plans.active_work(self.key), self.work)
            self.assertIn("Operating Systems exam date", [row["title"] for row in board()["changes"]])
            self.assertEqual(len(board()["changes"]), 2)
            trigger_board(app, "event", {"decision": "discard"})
            self.assertFalse(board()["changes"])
            self.assertEqual(self.plans.inputs(self.key, self.plans.current(self.key), self.work)[1], self.work)
            self.assertEqual(self.plans.progress(self.base)[self.missed], "Not studied")
            self.assertEqual(self.plans.pending_misses(self.base), ())

            save_exam_edit()
            changes = board()["changes"]
            with patch("preppilot.ui.planning.Gemini") as model:
                trigger_board(app, "event", {"decision": "apply"})
                model.assert_not_called()
                self.assertIn("Mark today", board()["notice"])
                self.assertEqual(board()["changes"], changes)
                self.assertEqual(self.plans.current(self.key).id, self.base)
            self.plans.mark(self.base, other, "Studied", self.day)
            with patch("preppilot.ui.planning.Gemini", return_value=lambda _: '{"sessions": []}'):
                trigger_board(app, "event", {"decision": "apply"})
                self.assertEqual(self.plans.current(self.key).id, self.base)
                self.assertTrue(board()["failure"])
                self.assertEqual(board()["changes"], changes)
            app.button(key="nav_Schedule").click().run()
            self.assertEqual(board()["changes"], changes)
            with patch("preppilot.ui.planning.Gemini", return_value=lambda _: self.rescheduled_sessions(days=2, completed=[other])):
                trigger_board(app, "decision", "apply")
                self.assertFalse(board()["changes"])
            active = self.plans.current(self.key)
            self.assertNotEqual(active.id, self.base)
            self.assertEqual(self.plans.progress(active.id), {self.done: "Studied", other: "Studied"})

    def test_update_failures_preserve_inputs_and_checkins_until_corrected(self):
        root = Path(__file__).resolve().parents[1]
        self.plans.save_inputs(self.key, self.base, 0, self.change.work)
        other = valid().sessions[2]
        self.plans.mark(self.base, other, "Studied", self.day)
        original_marks = self.plans.progress(self.base)

        def assert_pending():
            reopened = Plans(Store(self.plans.store.path))
            active = reopened.current(self.key)
            self.assertEqual(active.id, self.base)
            self.assertEqual(reopened.inputs(self.key, active, self.work), (1, self.change.work))
            self.assertEqual(reopened.progress(self.base), original_marks)
            self.assertEqual(reopened.pending_misses(self.base), (self.missed,))

        with patch.dict("os.environ", PREPPILOT_DB=str(self.plans.store.path)), patch(
            "preppilot.ui.planning.date", StudyDay
        ), patch("preppilot.ui.study_hours.date", StudyDay):
            app = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            with patch("preppilot.ui.planning.Gemini", side_effect=RuntimeError("Service unavailable")):
                trigger_board(app, "decision", "apply")
                self.assertFalse(app.exception)
                data = json.loads(app.get("bidi_component")[0].proto.json)
                self.assertEqual(data["failure"], "Service unavailable")
                self.assertTrue(data["changes"])
                assert_pending()

            app.button(key="nav_Topics Priority").click().run()
            app.button(key="schedule_update_open").click().run()
            with patch("preppilot.ui.planning.Gemini", return_value=lambda _: self.rescheduled_sessions(completed=[other])), patch.object(
                Plans, "save", side_effect=sqlite3.OperationalError("Save failed")
            ):
                app.button(key="schedule_update_apply").click().run()
                self.assertFalse(app.exception)
                self.assertIn("Save failed", app.error.values)
                self.assertFalse(any(b.key == "schedule_update_discard" for b in app.button))
                self.assertEqual(app.button(key="schedule_update_apply").label, "Try again")
                app.button(key="schedule_update_keep").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(any(b.key == "schedule_update_open" for b in app.button))
                assert_pending()

            app = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            app.button(key="nav_Study Hours").click().run()
            self.assertEqual(json.loads(app.get("bidi_component")[0].proto.json)["changes"], data["changes"])
            trigger_board(app, "event", {"action": "save", "hours": 7, "days": []})
            self.assertFalse(app.exception)
            revision, corrected = self.plans.inputs(self.key, self.plans.current(self.key), self.work)
            self.assertEqual(revision, 2)
            self.assertEqual(corrected.usual_hours, 7)
            self.assertEqual(corrected.verified, self.change.work.verified)
            self.assertEqual(self.plans.pending_misses(self.base), (self.missed,))
            with patch("preppilot.ui.planning.Gemini", return_value=lambda _: self.rescheduled_sessions(completed=[other])):
                trigger_board(app, "event", {"decision": "apply"})
            self.assertFalse(app.exception)
            self.assertFalse(json.loads(app.get("bidi_component")[0].proto.json)["changes"])
            self.assertEqual(self.plans.active_work(self.key).usual_hours, 7)
            self.assertEqual(self.plans.progress(self.plans.current(self.key).id), {self.done: "Studied", other: "Studied"})

    def test_staged_inputs_are_scoped_and_invalidate_a_pending_review(self):
        self.plans.save_inputs(self.key, self.base, 0, self.change.work)
        published = self.plans.current(self.key)
        reopened = Plans(Store(self.plans.store.path))
        self.assertEqual(reopened.inputs(self.key, published, self.work), (1, self.change.work))
        with self.assertRaisesRegex(ValueError, "inputs changed"):
            reopened.save_inputs(self.key, self.base, 0, self.work)
        proposal = generate_plan(self.work, lambda _: Draft(sessions=[]).model_dump_json(), change=self.change)
        proposal = proposal.model_copy(update={"input_revision": 1})
        version = reopened.save(self.key, proposal)
        reopened.save_inputs(self.key, self.base, 1, self.work)
        with self.assertRaisesRegex(ValueError, "Saved inputs changed"):
            reopened.decide(self.key, version, True)
        self.assertEqual(reopened.current(self.key).id, self.base)

    def test_recorded_replan(self):
        from preppilot.workflow.planning import Proposal
        from preppilot.workflow.replanning import review_change

        path = Path(__file__).resolve().parents[1] / "examples/TC001-replan.json"
        recorded = json.loads(path.read_bytes())
        proposal = Proposal.model_validate(recorded["proposal"])
        self.assertEqual(proposal.change.completed, (self.done,))
        self.assertEqual(proposal.change.missed, (self.missed,))
        for index, attempt in enumerate(proposal.rounds):
            current = review_change(proposal.change, attempt.draft)
            self.assertEqual(current.passed, attempt.report.passed)
            self.assertEqual(current.issues, () if current.passed else ("Move missed T3 after 2027-01-09.",))
            self.assertEqual(len(current.warnings), int(index == 0))
            if index == 0:
                self.assertIn("P2 practice", current.warnings[0])
        self.assertTrue(proposal.final.report.passed)
        self.assertIn(self.done, proposal.final.draft.sessions)
        self.assertNotIn(self.missed, proposal.final.draft.sessions)
