"""Bounded Scheduler and Reviewer loop for first drafts and student edits."""
from time import perf_counter
from typing import Callable

from google.genai.errors import ServerError
from httpx import TransportError

from preppilot.agents.reviewer import Report, review
from preppilot.agents.scheduler import Draft, propose
from preppilot.models import Record
from preppilot.storage import Workspace
from preppilot.workflow.coordinator import Step
from preppilot.workflow.replanning import Change, remaining, review_change

MAX_ROUNDS = 3


class Round(Record):
    draft: Draft | None
    report: Report | None
    steps: tuple[Step, ...]


class Proposal(Record):
    rounds: tuple[Round, ...]
    comment: str
    change: Change | None = None
    inputs: Workspace | None = None
    input_revision: int | None = None

    def workspace_inputs(self, initial: Workspace) -> Workspace:
        return self.change.work if self.change else (self.inputs or initial)

    @property
    def final(self) -> Round:
        return self.rounds[-1]


def generate_plan(work: Workspace, generate: Callable[[str], str],
                  previous: Draft | None = None, comment: str = "",
                  change: Change | None = None) -> Proposal:
    rounds = []
    feedback = ()
    for number in range(1, MAX_ROUNDS + 1):
        before = getattr(generate, "tokens", None)
        started = perf_counter()
        error = None
        try:
            if change:
                draft = remaining(change, generate, previous, feedback, comment)
            else:
                draft = propose(work, generate, previous, feedback, comment)
        except (ValueError, ServerError, TransportError, TimeoutError) as exc:
            error = type(exc).__name__
            draft = None
        step = Step(agent="Scheduler", attempt=number, error=error,
                    elapsed_ms=round((perf_counter()-started)*1000),
                    model=getattr(generate, "model", None),
                    tokens=generate.tokens-before if before is not None else None)
        if draft is None:
            rounds.append(Round(draft=None, report=None, steps=[step]))
            feedback += ("Return valid JSON with positive hours for every session.",)
            continue
        started = perf_counter()
        report = review_change(change, draft) if change else review(work, draft)
        check = Step(agent="Reviewer", attempt=number, error=None, tokens=None, model=None,
                     elapsed_ms=round((perf_counter()-started)*1000))
        rounds.append(Round(draft=draft, report=report, steps=[step, check]))
        if report.passed:
            break
        feedback = report.issues
        previous = draft
    return Proposal(rounds=rounds, comment=comment, change=change)
