import unittest
from unittest.mock import Mock

from pydantic import ValidationError

from preppilot.agents.scheduler import Draft, propose
from preppilot.storage import Workspace
from tests.test_storage import sample_flow


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.work = Workspace.from_flow(sample_flow())

    def test_prompt_and_revision(self):
        generate = Mock(return_value='{"sessions":[]}')
        propose(self.work, generate, Draft(sessions=[]), ("Retry T1",), "Keep Friday light")
        prompt = generate.call_args.args[0]
        for value in ['"2027-01-08": 0', '"2027-01-10": 5.5', "Retry T1", "Keep Friday light",
                      "Transactions", '"study_hours": 2.5', '"T5"', '"P2"']:
            self.assertIn(value, prompt)
        self.assertNotIn("quiz_score", prompt)
        self.assertNotIn("2027-01-15\":", prompt)

    def test_invalid_response(self):
        for reply in ["bad json", '{"sessions":[{"day":"2027-01-10","kind":"study",'
                      '"task":"T1","hours":-1}]}']:
            with self.assertRaises(ValidationError):
                propose(self.work, lambda _: reply)
