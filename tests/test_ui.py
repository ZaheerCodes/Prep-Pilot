from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


class PlannerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict("os.environ", PREPPILOT_DB=str(Path(directory.name) / "test.sqlite"))
        env.start()
        self.addCleanup(env.stop)

    def test_confirm_and_rank(self):
        sample = ROOT / "examples/verified.json"
        original = sample.read_bytes()
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=10).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title.values[-1], "Topic priorities")
        self.assertIn("Transactions", app.expander[-1].markdown[1].value)

        app.radio[0].set_value("Check data").run()
        app.select_slider[0].set_value(5)
        app.number_input(key="quiz_0_0").set_value(50.0)
        next(b for b in app.button if b.label == "Confirm and rank").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title.values[-1], "Topic priorities")
        self.assertIn("Deadlocks", app.expander[-1].markdown[1].value)

        app.radio[0].set_value("Check data").run()
        self.assertEqual(app.select_slider[0].value, 5)
        self.assertEqual(app.number_input(key="quiz_0_0").value, 50.0)
        self.assertEqual(sample.read_bytes(), original)
