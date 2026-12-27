import unittest
from pathlib import Path

from preppilot.models import RankingRequest
from preppilot.research import load_case
from preppilot.workflow.coordinator import Coordinator

CASE = Path(__file__).resolve().parents[1] / "docs/research/TC001"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.flow = Coordinator(load_case(CASE))
        self.request = RankingRequest.model_validate_json((CASE / "verified.json").read_bytes())
        self.reply = """{"courses":[
            {"name":"Operating Systems","exam_date":"2027-01-10","exam_time":null,"topics":[]},
            {"name":"Database Systems","exam_date":null,"exam_time":null,"topics":[]}
        ],"warnings":[]}"""

    def test_corrected_dates_drive_ranking(self):
        with self.assertRaises(ValueError):
            self.flow.confirm(self.request)
        self.flow.extract(lambda _: self.reply)
        self.assertFalse(self.flow.ranking)
        self.flow.extract(lambda _: self.fail("unexpected second call"))
        ranked = self.flow.confirm(self.request)
        self.assertEqual(ranked[1].days_left, 5)
        self.assertEqual(self.flow.transcript.courses[0].exam_date.day, 10)
        self.assertEqual([s.agent for s in self.flow.steps],
                         ["Document processing", "Document Reader", "Priority Analyst"])

    def test_retry_and_usage(self):
        replies = iter(["bad JSON", self.reply])

        def generate(prompt):
            generate.tokens += 100
            return next(replies)

        generate.tokens = 0
        self.flow.extract(generate)
        self.assertEqual([s.tokens for s in self.flow.steps], [None, 100, 100])
        self.assertEqual(self.flow.steps[-1].attempt, 2)
        self.assertIsNotNone(self.flow.steps[1].error)

    def test_retry_limit(self):
        with self.assertRaises(ValueError):
            self.flow.extract(lambda _: "bad JSON")
        self.assertEqual(len(self.flow.steps), 3)
        self.assertIsNone(self.flow.transcript)

    def test_configuration_error_does_not_retry(self):
        def missing_key(prompt):
            raise RuntimeError("missing key")

        with self.assertRaises(RuntimeError):
            self.flow.extract(missing_key)
        self.assertEqual(len(self.flow.steps), 2)

    def test_estimate_changes_are_atomic(self):
        self.flow.extract(lambda _: self.reply)
        ranked = self.flow.confirm(self.request)
        key = ("Operating Systems", "Deadlocks")
        self.flow.update_hours({key: 1.5})
        self.assertEqual(self.flow.ranking[1].hours, 1.5)
        self.assertEqual(self.flow.ranking[1].priority, ranked[1].priority)
        self.assertEqual(self.flow.ranking[3].hours, 2.5)
        with self.assertRaises(ValueError):
            self.flow.update_hours({key: 0})
        self.assertEqual(self.flow.ranking[1].hours, 1.5)
