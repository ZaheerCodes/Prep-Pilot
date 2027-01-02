import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.components.v2.bidi_component.main import _make_trigger_id
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def select_agenda_row(app, index):
    widget = app.dataframe[0]
    states = app._tree.get_widget_states()
    states.widgets.add(id=widget.proto.id, string_value=json.dumps({"selection": {"rows": [index]}}))
    return app._run(states)


def trigger_board(app, name, value):
    board = app.get("bidi_component")[0].proto
    states = app._tree.get_widget_states()
    event = {"event": name, "value": value}
    states.widgets.add(id=_make_trigger_id(board.id, "events"), json_trigger_value=json.dumps([event]))
    return app._run(states)


class PlannerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", PREPPILOT_DB=str(Path(directory.name) / "test.sqlite"))
        env.start()
        self.addCleanup(env.stop)

    def test_repeated_saves_refresh_the_same_board(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        app.button(key="nav_Study Hours").click().run()
        board = app.get("bidi_component")[0].proto
        for hours in (2, 2, 3):
            trigger_board(app, "event", {"action": "save", "hours": hours, "days": []})
            self.assertFalse(app.exception)
            updated = app.get("bidi_component")[0].proto
            self.assertEqual(updated.id, board.id)
            self.assertEqual(json.loads(updated.json)["hours"], hours)
            # Streamlit skips the JS render if the entire response is identical.
            self.assertNotEqual(updated.json, board.json)
            board = updated

    def test_navigation_and_empty_states(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
        self.assertEqual(app.title.values, ["Study schedule"])
        self.assertEqual(app.subheader.values, ["Agenda"])
        self.assertFalse(app.dataframe)
        self.assertFalse(app.button_group)
        self.assertTrue(any("No active schedule" in item.value for item in app.get("html")))
        pages = (("Schedule", "Study schedule"), ("Datesheet", "Datesheet"),
                 ("Courses", "Courses"), ("Topics", "Topics and priorities"),
                 ("Calendar sync", "Calendar sync"), ("Schedule History", "Schedule History"),
                 ("Practice", "Practice"), ("Evaluation", "Evaluation"))
        self.assertEqual([button.label for button in app.sidebar.button], [page for page, _ in pages])
        config = next(message.page_config_changed for message in app._last_run_msgs
                      if message.HasField("page_config_changed"))
        self.assertEqual(config.initial_sidebar_state, config.LOCKED)
        headings = [element.value for element in app.sidebar.get("html")]
        self.assertTrue(any(">Tools</h2>" in item for item in headings))
        self.assertFalse(any(">Workspace<" in item for item in headings))
        for page, title in pages:
            app.button(key=f"nav_{page}").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.title.values, [title])
            self.assertFalse(any(select.key == "workspace_pick" for select in app.selectbox))
            active = [button.label for button in app.sidebar.button if button.proto.type == "primary"]
            self.assertEqual(active, [page])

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
        app.button(key="nav_Practice").click().run()
        app.button(key="practice_return").click().run()
        self.assertIsNone(app.session_state.workspace)
