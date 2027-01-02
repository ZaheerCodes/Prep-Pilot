"""Bounded Scheduler and Reviewer loop for first drafts and student edits."""
from collections import Counter
from time import perf_counter
from typing import Callable

from google.genai.errors import ServerError
from httpx import TransportError

from preppilot.agents.reviewer import Report, review
from preppilot.agents.scheduler import Draft, proportional_draft, propose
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
        called = False

        def request(prompt):
            nonlocal called
            called = True
            return generate(prompt)

        try:
            if change:
                draft = remaining(change, request, previous, feedback, comment)
            else:
                draft = propose(work, request, previous, feedback, comment)
        except (ValueError, ServerError, TransportError, TimeoutError) as exc:
            error = type(exc).__name__
            draft = None
        step = Step(agent="Scheduler", attempt=number, error=error,
                    elapsed_ms=round((perf_counter()-started)*1000),
                    model=getattr(generate, "model", None) if called else None,
                    tokens=generate.tokens-before if before is not None else None)
        if draft is None:
            rounds.append(Round(draft=None, report=None, steps=[step]))
            feedback += ("Return valid JSON with positive hours for every session.",)
            continue
        started = perf_counter()
        report = review_change(change, draft) if change else review(work, draft)
        check = Step(agent="Reviewer", attempt=number, error=None, tokens=None, model=None,
                     elapsed_ms=round((perf_counter()-started)*1000))
        steps = [step, check]
        # A valid model draft can still leave hours unused or spend study time
        # on optional work. Rebuild against actual availability, never the
        # model's chosen study total. Keep the original if repair is invalid.
        target = change.work if change else work
        # Completed sessions are already in the combined draft. Merging a
        # second block into one would mark unfinished hours as studied.
        collision = False
        if called and change and not report.passed:
            counts = Counter((b.task, b.kind, b.day) for b in draft.sessions)
            collision = any(counts[b.task, b.kind, b.day] > 1
                            for b in change.completed if b.day == change.start)
        if collision or (called and report.passed and report.covered < len(target.ranking)):
            started = perf_counter()
            args = ((change.start, change.completed, change.missed, change.retired_study)
                    if change else (target.verified.as_of,))
            repaired = proportional_draft(target, *args, fill_available=True)
            checked = review_change(change, repaired) if change else review(target, repaired)
            if checked.passed and (collision or checked.covered > report.covered):
                draft, report = repaired, checked
            steps.append(Step(agent="Study allocation", attempt=number, error=None,
                              elapsed_ms=round((perf_counter()-started)*1000),
                              model=None, tokens=None))
        rounds.append(Round(draft=draft, report=report, steps=steps))
        if report.passed or not called:
            break
        feedback = report.issues
        previous = draft
    return Proposal(rounds=rounds, comment=comment, change=change)
