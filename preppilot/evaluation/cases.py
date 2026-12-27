"""Version 1 case discovery and reproducible variations on the synthetic example."""
from dataclasses import dataclass
from pathlib import Path
import json

from preppilot.models import RankingRequest
from preppilot.research import load_case
from preppilot.setup import Setup

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "docs/research/TC001"


@dataclass(frozen=True)
class Case:
    name: str
    category: str
    description: str
    folder: Path
    changes: dict


def cases() -> dict[str, Case]:
    presets = json.loads((ROOT / "examples/scenarios.json").read_text(encoding="utf8"))
    result = {name: Case(name, category, description, SAMPLE, changes)
              for name, category, description, changes in presets}
    for root in (ROOT / "docs/research", ROOT / "data/cases"):
        for path in sorted(root.glob("*/case.json")):
            if path.parent == SAMPLE:
                continue
            name = str(path.parent.relative_to(ROOT)).replace("\\", "/")
            result[name] = Case(name, "Custom", path.parent.name, path.parent, {})
    return result


def load_inputs(case: Case) -> tuple[Setup, RankingRequest]:
    setup = load_case(case.folder)
    verified = RankingRequest.model_validate_json((case.folder / "verified.json").read_bytes())
    if (verified.as_of != setup.as_of or
            {c.name for c in verified.courses} != {c.name for c in setup.courses}):
        raise ValueError("Planning date or course tags disagree with the reference")
    data = setup.model_dump()
    answer = verified.model_dump()
    edits = case.changes
    if "usual_hours" in edits:
        data["usual_hours"] = edits["usual_hours"]
    if "overrides" in edits:
        data["overrides"] = edits["overrides"]
    if edits.get("no_papers"):
        data["courses"][0]["past_papers"] = ()
        for row in answer["courses"][0]["topics"]:
            row["marks"] = 0
    if "topic" in edits:
        answer["courses"][0]["topics"][1].update(edits["topic"])
    if edits.get("missing_outline"):
        del data["courses"][0]["outline"]
    if edits.get("duplicate_course"):
        data["courses"][1]["name"] = data["courses"][0]["name"]
    return Setup.model_validate(data), RankingRequest.model_validate(answer)
