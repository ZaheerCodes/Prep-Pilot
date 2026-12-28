import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from preppilot.agents.reader import Transcript
from preppilot.agents.scheduler import Draft
from preppilot.evaluation.cases import ROOT, cases, load_inputs
from preppilot.evaluation.experiment import CONFIGS, Grade, SingleResult, evaluate
from preppilot.evaluation.results import batches, export_csv, load_batch, run_batch, summary
from preppilot.storage import Store
from tests.test_planning import valid


class Model:
    model = "fixture"

    def __init__(self, schema, temperature=None):
        self.schema = schema
        self.temperature = temperature
        self.tokens = 0
        self.responses = []

    def __call__(self, prompt):
        self.tokens += 20
        if self.schema is Grade:
            assert self.temperature == 0
            reply = dict(score=4, hallucination=False, reason="test")
        else:
            raw = json.loads((ROOT / "examples/TC001-run.json").read_bytes())["reader"]
            if self.schema is SingleResult:
                reply = dict(transcript=raw, draft={"sessions": []})
            elif self.schema is Transcript:
                assert "quiz_score" not in prompt
                reply = raw
            elif self.schema is Draft:
                reply = valid().model_dump(mode="json")
        self.responses.append(json.dumps(reply))
        return self.responses[-1]


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "runs.sqlite")
        self.cases = cases()

    def test_configurations_and_independent_judge(self):
        results = [evaluate(self.cases["S01"], k, factory=Model) for k in CONFIGS]
        self.assertEqual([r["calls"] for r in results], [1, 2, 4, 2])
        self.assertEqual([r["success"] for r in results], [False, False, False, True])
        self.assertEqual(len({r["input_id"] for r in results}), 1)
        self.assertTrue(all(r["extraction_exact"] for r in results))
        self.assertEqual(results[-1]["tokens"], 40)
        self.assertEqual(results[-1]["judge_tokens"], 20)
        self.assertEqual(results[-1]["score"], 4)
        self.assertEqual(results[0]["task_map"]["P2"][0], "Database Systems")
        self.assertEqual(summary(results)[0]["Pass %"], 100)

    def test_cases_and_validation(self):
        for case in self.cases.values():
            if case.category == "Invalid":
                row = evaluate(case, "A", factory=Model)
                self.assertEqual(row["status"], "input rejected")
                self.assertTrue(row["success"])
                self.assertEqual(row["calls"], 0)
            elif case.category != "Custom":
                load_inputs(case)
        self.assertFalse(load_inputs(self.cases["S03"])[0].courses[0].past_papers)

    def test_failed_call_and_grade_are_distinct(self):
        def broken(*args, **kwargs):
            raise TimeoutError()
        row = evaluate(self.cases["S01"], "D", factory=broken)
        self.assertEqual(row["status"], "error")
        self.assertIsNone(row["violations"])
        row = evaluate(self.cases["S01"], "D", factory=lambda schema, **kw:
                       broken() if schema is Grade else Model(schema))
        self.assertTrue(row["success"])
        self.assertEqual(row["judge_error"], "TimeoutError")
        self.assertIsNone(row["score"])
        self.assertIsNone(summary([row])[0]["Pass %"])

    def test_batch_and_csv(self):
        batch = run_batch(self.store, [self.cases["S01"]], "AD", 2, False,
                          run=lambda *a, **kw: evaluate(*a, **kw, factory=Model))
        reopened = Store(self.store.path)
        self.assertIn(batch, batches(reopened))
        rows = load_batch(reopened, batch)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r["score"] is None for r in rows))
        exported = list(csv.DictReader(StringIO(export_csv(rows))))
        self.assertEqual([row["repeat"] for row in exported], ["1", "1", "2", "2"])
        self.assertEqual(exported[-1]["success"], "True")
        self.assertFalse(reopened.choices())

    def test_ui_run_and_reload(self):
        with patch.dict("os.environ", PREPPILOT_DB=str(self.store.path)):
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
            self.assertFalse(app.exception)
            app.button(key="nav_Evaluation").click().run()
            app.multiselect[0].set_value(["I02"])
            app.button(key="run_tests").click().run()
            self.assertFalse(app.exception)
            batch = next(iter(batches(self.store)))
            self.assertEqual(len(load_batch(self.store, batch)), 4)
            self.assertEqual(app.session_state.selected_batch, batch)
            app.run()
            self.assertFalse(app.exception)
