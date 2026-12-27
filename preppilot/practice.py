"""Move a recorded scenario to today's date for an offline walkthrough."""
from datetime import date
import json
from pathlib import Path

from preppilot.agents.reviewer import review
from preppilot.agents.scheduler import Draft
from preppilot.plans import Plans
from preppilot.storage import Store, Workspace
from preppilot.workflow.planning import Proposal, Round


def practice_draft(store: Store, today: date) -> int:
    path = Path(__file__).resolve().parents[1] / "examples/TC001-extra-hour.json"
    record = json.loads(path.read_bytes())
    source = Workspace.model_validate(dict(record["workspace"], steps=[]))
    shift = today - source.verified.as_of
    data = source.model_dump()
    data["practice"] = True
    data["verified"]["as_of"] = today
    for course in data["verified"]["courses"]:
        course["exam_date"] += shift
    data["overrides"] = {day + shift: hours for day, hours in source.overrides.items()}
    work = Workspace.model_validate(data)
    key = store.save(work)
    plans = Plans(store)
    history = plans.history(key)
    if any(v.status in ("draft", "approved") for v in history):
        return key
    original = Proposal.model_validate(record["proposal"]).final.draft
    draft = Draft(sessions=[s.model_copy(update={"day": s.day + shift}) for s in original.sessions])
    report = review(work, draft)
    if not report.passed:
        raise ValueError("The recorded plan no longer satisfies the scheduling rules.")
    result = Round(draft=draft, report=report, steps=[])
    plans.save(key, Proposal(rounds=[result], comment="Practice draft based on the S01 recording."))
    return key
