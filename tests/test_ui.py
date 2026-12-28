import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def select_agenda_row(app, index):
    widget = app.dataframe[0]
    states = app._tree.get_widget_states()
    states.widgets.add(id=widget.proto.id, string_value=json.dumps({"selection": {"rows": [index]}}))
    return app._run(states)



class PlannerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", PREPPILOT_DB=str(Path(directory.name) / "test.sqlite"))
        env.start()
        self.addCleanup(env.stop)

    def test_navigation_and_empty_states(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
        self.assertEqual(app.title.values, ["Study schedule"])
        for page, title in (("Datesheet", "Datesheet"), ("Materials & hours", "Materials and study hours"),
                            ("Topics", "Topics and priorities"), ("Calendar sync", "Calendar sync"),
                            ("Practice", "Practice"), ("Evaluation", "Evaluation")):
            app.button(key=f"nav_{page}").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.title.values, [title])
            self.assertEqual(app.selectbox(key="workspace_pick").value, "new")

    def test_recorded_runs_use_read_only_workspace(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
        for scenario, expected in (
            ("original", "Draft review"), ("extra-hour", "Agenda"), ("replan", "Draft changes")
        ):
            app.button(key="nav_Practice").click().run()
            app.button(key=f"recorded:{scenario}").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state.page, "Schedule")
            self.assertIn(expected, app.subheader.values)
            self.assertFalse(any(b.key in {"plan_approve", "replan_approve"} for b in app.button))
            app.button(key="nav_Topics").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.data_editor)
            self.assertFalse(any(b.key == "verify" for b in app.button))
        app.selectbox(key="workspace_pick").set_value("new").run()
        self.assertIsNone(app.session_state.workspace)
