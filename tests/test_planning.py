from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest

from preppilot.agents.reviewer import review
from preppilot.agents.scheduler import Draft, Session
from preppilot.plans import Plans
from preppilot.storage import Store, Workspace
from preppilot.workflow.planning import generate_plan
from tests.test_storage import sample_flow


def valid():
    sessions = []
    def add(day, task, kind, hours):
        sessions.append(Session(task=task, day=date(2027, 1, day), kind=kind, hours=hours))

    for task, day, hours in [("T2", 7, 4), ("T3", 9, 2), ("T5", 9, 3),
                             ("T1", 10, 4), ("T4", 12, 2.5)]:
        add(day, task, "study", hours)
    for task in ["T2", "T3", "T5"]:
        for day in [10, 11]:
            add(day, task, "revision", .25)
    for task in ["T1", "T4"]:
        for day in [13, 14]:
            add(day, task, "revision", .25)
    add(11, "P1", "practice", 1)
    add(14, "P2", "practice", 1)
    return Draft(sessions=sessions)


def feasible():
    work = Workspace.from_flow(sample_flow())
    return work.model_copy(update={"overrides": {**work.overrides, date(2027, 1, 9): 5.0}})


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.work = feasible()

    def test_same_request_only_one_extra_hour(self):
        report = review(self.work, valid())
        self.assertTrue(report.passed, report.issues)
        self.assertEqual(report.required, 20)
        self.assertEqual(report.capacity, 30.5)
        blocked = review(Workspace.from_flow(sample_flow()), valid())
        self.assertFalse(blocked.passed)
        self.assertIn("2027-01-09 uses 5h of 4h", blocked.issues[0])

    def test_invalid_blocks(self):
        for block in [
            Session(day=date(2027, 1, 8), task="T3", kind="study", hours=1),
            Session(day=date(2027, 1, 12), task="T2", kind="revision", hours=.25),
            Session(day=date(2027, 1, 6), task="P1", kind="practice", hours=1),
            Session(day=date(2027, 1, 10), task="T99", kind="study", hours=2),
            Session(day=date(2027, 1, 10), task="T1", kind="practice", hours=2),
            valid().sessions[0],
        ]:
            with self.subTest(block=block):
                self.assertFalse(review(self.work, Draft(sessions=(*valid().sessions, block))).passed)

    def test_missing_practice_and_overall_capacity(self):
        draft = Draft(sessions=valid().sessions[:-1])
        report = review(self.work, draft)
        self.assertTrue(report.passed)
        self.assertIn("practice", report.warnings[0])
        blocked = self.work.model_copy(update={"usual_hours": 0, "overrides": {}})
        report = review(blocked, valid())
        self.assertTrue(any("Total capacity" in issue for issue in report.issues))

    def test_repair_and_limit(self):
        prompts = []
        def fix(prompt):
            prompts.append(prompt)
            return (valid() if len(prompts) > 1 else Draft(sessions=[])).model_dump_json()
        proposal = generate_plan(self.work, fix, valid(), "Keep Saturday light")
        self.assertIn("Keep Saturday light", prompts[0])
        self.assertIn("schedule is empty", prompts[1])
        self.assertTrue(proposal.final.report.passed)
        self.assertEqual(len(proposal.rounds), 2)
        failed = generate_plan(self.work, lambda _: '{"sessions":[]}')
        self.assertEqual(len(failed.rounds), 3)
        self.assertIn("Paging", failed.final.report.omitted[0])
        invalid = generate_plan(self.work, lambda _: "invalid")
        self.assertEqual(len(invalid.rounds), 3)
        self.assertIsNone(invalid.final.draft)

    def test_approval_after_restart(self):
        good = generate_plan(self.work, lambda _: valid().model_dump_json())
        bad = generate_plan(self.work, lambda _: '{"sessions":[]}')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "planner.sqlite"
            store = Store(path)
            key = store.save(self.work)
            plans = Plans(store)
            original = plans.save(key, good)
            plans.decide(key, original, True, "Approved")
            invalid = plans.save(key, bad)
            with self.assertRaises(ValueError):
                plans.decide(key, invalid, True)
            plans.decide(key, invalid, False, "Too much work")
            with self.assertRaises(ValueError):
                plans.decide(key, invalid, True)
            history = Plans(Store(path)).history(key)
            self.assertEqual([v.status for v in history], ["rejected", "approved"])
            self.assertEqual(history[0].comment, "Too much work")
            replacement = plans.save(key, good)
            plans.decide(key, replacement, True)
            self.assertEqual(plans.history(key)[-1].status, "superseded")

    def test_partial_schedule_summary(self):
        from preppilot.ui.schedule_board import schedule_report
        draft = Draft(sessions=[valid().sessions[0]])
        from preppilot.workflow.planning import Proposal, Round
        proposal = Proposal(rounds=[Round(draft=draft, report=review(self.work, draft), steps=[])], comment="")
        summary = schedule_report(self.work, proposal)
        self.assertFalse(summary["failed"])
        self.assertEqual((summary["requested"], summary["allocated"]), (15.5, 4))
        self.assertEqual((summary["included"], summary["full"], summary["topics"]), (1, 1, 5))
        self.assertEqual((summary["practice"], summary["revisions"]), (0, 0))
        self.assertIn("Paging (Operating Systems) was omitted", " ".join(summary["details"]))

    def test_browser_workflow(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ui.sqlite"
            store = Store(path)
            key = store.save(self.work)
            root = Path(__file__).resolve().parents[1]

            def open_app():
                return AppTest.from_file(str(root / "app.py"), default_timeout=20).run()

            requests = []

            def generate(prompt):
                requests.append(prompt)
                return (Draft(sessions=[]) if len(requests) <= 3 else valid()).model_dump_json()

            with patch.dict("os.environ", PREPPILOT_DB=str(path)), patch(
                "preppilot.ui.planning.Gemini", return_value=generate
            ):
                app = open_app()
                self.assertFalse(app.exception)
                self.assertIsNone(Plans(store).current(key))
                self.assertEqual(len(requests), 3)
                import json
                from tests.test_ui import trigger_board
                failed = json.loads(app.get("bidi_component")[0].proto.json)["report"]
                self.assertTrue(failed["failed"])
                self.assertEqual(failed["attempts"], 3)
                trigger_board(app, "decision", "retry")
                self.assertFalse(app.exception)
                self.assertEqual(len(requests), 4)
                restored = open_app()
                self.assertFalse(restored.exception)
                self.assertIsNone(json.loads(restored.get("bidi_component")[0].proto.json)["report"])
                self.assertEqual(Plans(store).history(key)[0].status, "approved")
                restored.button(key="nav_Schedule History").click().run()
                self.assertFalse(restored.exception)
                self.assertIn("Active", restored.dataframe[0].value["Status"].tolist())
                self.assertEqual(len(requests), 4)

    def test_recorded_drafts(self):
        from preppilot.workflow.planning import Proposal
        root = Path(__file__).resolve().parents[1]
        import json
        for label in ("original", "extra-hour"):
            data = json.loads((root / "examples" / f"TC001-{label}.json").read_bytes())
            work = Workspace.model_validate(dict(data["workspace"], steps=[]))
            result = Proposal.model_validate(data["proposal"])
            for index, attempt in enumerate(result.rounds):
                # Archived reports used hard revision and coverage requirements.
                current = review(work, attempt.draft)
                self.assertEqual(current.scheduled, attempt.report.scheduled)
                self.assertEqual(current.covered, attempt.report.covered)
                if label == "extra-hour":
                    self.assertEqual(current, attempt.report)
                else:
                    self.assertTrue(current.warnings)
                    self.assertEqual(current.passed, index == 1)
                    if index != 1:
                        self.assertIn("Merge duplicate", current.issues[0])
            self.assertEqual(result.final.report.passed, label == "extra-hour")
