"""Run the two-agent demo on a research folder and print a JSON run record."""
import argparse
import json
from pathlib import Path

from preppilot.agents.reader import Transcript
from preppilot.models import RankingRequest
from preppilot.research import load_case
from preppilot.services.gemini import Gemini
from preppilot.workflow.coordinator import Coordinator


def run_case(folder: Path, generate) -> dict:
    flow = Coordinator(load_case(folder))
    transcript = flow.extract(generate)
    # Replay a student's manual corrections only AFTER extraction finishes.
    verified = RankingRequest.model_validate_json((folder / "verified.json").read_bytes())
    ranked = flow.confirm(verified)
    return {
        "case_id": folder.name,
        "verification": "Replayed from verified.json",
        "raw_responses": generate.responses,
        "reader": transcript.model_dump(mode="json"),
        "verified": verified.model_dump(mode="json"),
        "ranking": [topic.model_dump() for topic in ranked],
        "steps": [step.model_dump() for step in flow.steps],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Case directory whose document text will go to Gemini")
    args = parser.parse_args()
    print(json.dumps(run_case(args.folder, Gemini(Transcript)), indent=2))
