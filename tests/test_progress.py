from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preppilot.agents.scheduler import Session
from preppilot.plans import Plans
from preppilot.storage import Store
from preppilot.workflow.planning import generate_plan
from tests.test_planning import feasible, valid


class ProgressTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "progress.sqlite")
        self.work = feasible()
        self.key = self.store.save(self.work)
        self.plans = Plans(self.store)
        self.version = self.plans.save(self.key, generate_plan(self.work, lambda _: valid().model_dump_json()))
        self.block = valid().sessions[0]

    def test_approved_due_sessions_only(self):
        with self.assertRaises(ValueError):
            self.plans.mark(self.version, self.block, "Studied", self.block.day)
        self.plans.decide(self.key, self.version, True)
        with self.assertRaises(ValueError):
            self.plans.mark(self.version, self.block, "Studied", date(2027, 1, 6))
        with self.assertRaises(ValueError):
            self.plans.mark(self.version, Session(day=self.block.day, task="T9", kind="study",
                                                   hours=1), "Studied", self.block.day)

    def test_persistence_and_correction(self):
        self.plans.decide(self.key, self.version, True)
        self.plans.mark(self.version, self.block, "Not studied", self.block.day)
        self.assertEqual(Plans(self.store).progress(self.version), {self.block: "Not studied"})
        self.plans.mark(self.version, self.block, "Studied", self.block.day)
        self.assertEqual(self.plans.progress(self.version), {self.block: "Studied"})
