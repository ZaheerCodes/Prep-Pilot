from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from preppilot.plans import Plans
from preppilot.practice import practice_draft
from preppilot.services.calendar import events_for
from preppilot.storage import Store
from tests.test_ui import select_agenda_row


class PracticeTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "test.sqlite")

    def test_date_shift_and_approval(self):
        day = date(2028, 2, 29)
        key = practice_draft(self.store, day)
        plans = Plans(self.store)
        version = plans.history(key)[0]
        self.assertTrue(version.proposal.final.report.passed)
        self.assertEqual(min(s.day for s in version.proposal.final.draft.sessions), day)
        plans.decide(key, version.id, True)
        self.assertEqual(practice_draft(self.store, day), key)
        self.assertEqual(len(plans.history(key)), 1)
        with self.assertRaises(ValueError):
            events_for(plans, key, version.id, day)

    def test_offline_walkthrough(self):
        root = Path(__file__).resolve().parents[1]
        with patch.dict("os.environ", PREPPILOT_DB=str(self.store.path)), patch(
                "preppilot.services.gemini.Gemini.__call__") as model:
            app = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            app.button(key="nav_Practice").click().run()
            app.button(key="open_practice").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state.page, "Schedule")
            select_agenda_row(app, 0)
            next(b for b in app.button if b.label == "Studied").click().run()
            self.assertFalse(app.exception)
            plans = Plans(self.store)
            approved = plans.current(app.session_state.workspace)
            self.assertIn("Studied", plans.progress(approved.id).values())
            app.button(key="nav_Calendar sync").click().run()
            self.assertTrue(app.button(key=f"sync_{approved.id}").disabled)
            app.button(key="nav_Practice").click().run()
            app.button(key="practice_return").click().run()
            self.assertIsNone(app.session_state.workspace)
            app.button(key="nav_Practice").click().run()
            app.button(key="open_practice").click().run()
            self.assertEqual(app.session_state.workspace, approved.workspace)
            app.button(key="nav_Calendar sync").click().run()
            self.assertTrue(app.button(key=f"sync_{approved.id}").disabled)
            model.assert_not_called()
