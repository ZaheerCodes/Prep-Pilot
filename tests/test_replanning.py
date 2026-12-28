from datetime import date, timedelta
from pathlib import Path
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
from tests.test_ui import select_agenda_row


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

    def replacement(self):
        sessions = []
        for block in valid().sessions[1:]:
            if block.task == self.missed.task:
                block = block.model_copy(update={"day": block.day.replace(day=block.day.day+1)})
            sessions.append(block)
        generate = Mock(return_value=Draft(sessions=sessions).model_dump_json())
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

        class Day(date):
            @classmethod
            def today(cls):
                return date(2027, 1, 9)

        with patch.dict("os.environ", PREPPILOT_DB=str(self.plans.store.path)), patch(
            "preppilot.ui.planning.date", Day
        ), patch("preppilot.ui.setup.date", Day):
            app = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.subheader.values, ["Agenda"])
            self.assertTrue(any(button.key == "schedule_update_open" for button in app.button))
            select_agenda_row(app, 0)
            app.button(key=f"mark:{self.base}:Studied").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(self.plans.progress(self.base)[self.missed], "Studied")
            self.assertEqual(app.dataframe[0].value["Progress"].tolist(), ["Studied", "Pending"])
            self.assertFalse(any(button.key == "schedule_update_open" for button in app.button))
            app.button_group(key=f"agenda_scope:{self.key}").set_value("All days").run()
            app.button_group(key=f"agenda_scope:{self.key}").set_value("Today").run()
            app.button(key=f"mark:{self.base}:Not studied").click().run()
            self.assertEqual(self.plans.progress(self.base)[self.missed], "Not studied")

            def save_exam_edit():
                editor = app.data_editor[0]
                app.session_state[editor.key] = {"edited_rows": {0: {"Exam date": "2027-01-14"}},
                                                "added_rows": [], "deleted_rows": []}
                app.run()

            app.button(key="nav_Datesheet").click().run()
            save_exam_edit()
            self.assertFalse(app.exception)
            revision, staged = self.plans.inputs(self.key, self.plans.current(self.key), self.work)
            self.assertEqual(revision, 1)
            self.assertEqual(staged.verified.courses[0].exam_date, date(2027, 1, 14))
            self.assertEqual(self.plans.active_work(self.key), self.work)
            app.button(key="schedule_update_open").click().run()
            self.assertTrue(any("Operating Systems exam date" in item.value for item in app.get("html")))
            self.assertTrue(any('aria-hidden="true">2</span>' in item.value for item in app.get("html")))
            app.button(key="schedule_update_discard").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(any(button.key == "schedule_update_open" for button in app.button))
            self.assertEqual(self.plans.inputs(self.key, self.plans.current(self.key), self.work)[1], self.work)
            self.assertEqual(self.plans.progress(self.base)[self.missed], "Not studied")
            self.assertEqual(self.plans.pending_misses(self.base), ())

            save_exam_edit()
            sessions = []
            for block in valid().sessions[1:]:
                if block.task == self.missed.task:
                    block = block.model_copy(update={"day": block.day + timedelta(days=2)})
                sessions.append(block)

            def scheduler(_):
                return Draft(sessions=sessions).model_dump_json()

            app.button(key="schedule_update_open").click().run()
            with patch("preppilot.ui.planning.Gemini", return_value=lambda _: '{"sessions": []}'):
                app.button(key="schedule_update_apply").click().run()
                self.assertEqual(self.plans.current(self.key).id, self.base)
                self.assertTrue(app.error)
            with patch("preppilot.ui.planning.Gemini", return_value=scheduler):
                app.button(key="schedule_update_apply").click().run()
                self.assertFalse(app.exception)
                self.assertFalse(any(button.key == "schedule_update_open" for button in app.button))
            active = self.plans.current(self.key)
            self.assertNotEqual(active.id, self.base)
            self.assertEqual(self.plans.progress(active.id), {self.done: "Studied"})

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
        import json
        from preppilot.workflow.planning import Proposal
        from preppilot.workflow.replanning import review_change

        path = Path(__file__).resolve().parents[1] / "examples/TC001-replan.json"
        recorded = json.loads(path.read_bytes())
        proposal = Proposal.model_validate(recorded["proposal"])
        self.assertEqual(proposal.change.completed, (self.done,))
        self.assertEqual(proposal.change.missed, (self.missed,))
        for attempt in proposal.rounds:
            self.assertEqual(review_change(proposal.change, attempt.draft), attempt.report)
        self.assertTrue(proposal.final.report.passed)
        self.assertIn(self.done, proposal.final.draft.sessions)
        self.assertNotIn(self.missed, proposal.final.draft.sessions)
