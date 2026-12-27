import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preppilot.models import RankingRequest
from preppilot.research import load_case
from preppilot.storage import Store, Workspace
from preppilot.workflow.coordinator import Coordinator

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "docs/research/TC001"


def sample_flow():
    flow = Coordinator(load_case(CASE))
    record = json.loads((ROOT / "examples/TC001-run.json").read_text())
    flow.extract(lambda _: record["raw_responses"][0])
    flow.confirm(RankingRequest.model_validate_json((CASE / "verified.json").read_bytes()))
    return flow


class StorageTests(unittest.TestCase):
    def test_reopen_and_preserve_versions(self):
        flow = sample_flow()
        original = Workspace.from_flow(flow)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite"
            db = Store(path)
            first = db.save(original)
            self.assertEqual(first, db.save(original))
            flow.update_hours({("Operating Systems", "Paging"): 2.5})
            second = db.save(Workspace.from_flow(flow))
            reopened = Store(path)
            self.assertEqual(list(reopened.choices()), [second, first])
            self.assertEqual(reopened.load(first), original)
            self.assertEqual(reopened.load(second).ranking[-1].hours, 2.5)
            self.assertNotIn(b"%PDF", path.read_bytes())
            with self.assertRaises(KeyError):
                reopened.load(999)

    def test_requires_confirmation(self):
        with self.assertRaises(ValueError):
            Workspace.from_flow(Coordinator(load_case(CASE)))
