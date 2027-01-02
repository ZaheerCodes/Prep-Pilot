"""Independent arithmetic and calendar checks. No LLM calls."""
from collections import defaultdict
from datetime import date
from math import isclose

from preppilot.agents.scheduler import (
    Draft, MIN_STUDY, PRACTICE_HOURS, REVISION_HOURS, STUDY_STEP, calendar, exams, topics,
)
from preppilot.models import Record
from preppilot.storage import Workspace


class Report(Record):
    issues: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    omitted: tuple[str, ...]
    required: float
    scheduled: float
    capacity: float
    covered: int

    @property
    def passed(self) -> bool:
        return not self.issues


def bottlenecks(work: Workspace) -> list[str]:
    """Only report blockers that preclude any study at all."""
    limits = calendar(work)
    if not any(limits.values()):
        return ["No study hours are available before the exams."]
    if sum(int(h / STUDY_STEP) for h in limits.values()) * STUDY_STEP < MIN_STUDY:
        return ["No topic can fit the minimum 30 minutes of study before the exams."]
    return []


def review(work: Workspace, draft: Draft) -> Report:
    limits = calendar(work)
    tasks, papers = topics(work), exams(work)
    deadlines = {c.name: c.exam_date for c in papers.values()}
    study = defaultdict(list)
    revisions = defaultdict(list)
    practice = defaultdict(list)
    used = defaultdict(float)
    issues = []
    warnings = []
    if not draft.sessions:
        issues.extend(bottlenecks(work) or ["The schedule is empty."])
    seen = set()
    for block in draft.sessions:
        key, day = block.task, block.day
        used[day] += block.hours
        identity = (day, key, block.kind)
        if identity in seen:
            issues.append(f"Merge duplicate {key} {block.kind} entries on {day}.")
        seen.add(identity)
        if key in tasks and block.kind in ("study", "revision"):
            deadline = deadlines[tasks[key].course]
            if block.kind == "study":
                study[key].append(block)
            else:
                revisions[key].append(block)
        elif key in papers and block.kind == "practice":
            deadline = papers[key].exam_date
            practice[key].append(block)
        else:
            issues.append(f"Remove unknown or mismatched {key} {block.kind} on {day}.")
            continue
        if day < work.verified.as_of or day >= deadline:
            issues.append(f"Move {key} {block.kind} on {day} to {work.verified.as_of} or later, before {deadline}.")

    for day, hours in sorted(used.items()):
        limit = limits.get(day, 0)
        if hours > limit + 1e-8:
            issues.append(f"{day} uses {hours:g}h of {limit:g}h. Move {hours-limit:g}h elsewhere.")

    omitted = []
    covered = 0
    for key, row in tasks.items():
        hours = sum(b.hours for b in study[key])
        if not study[key]:
            omitted.append(f"{row.course} / {row.topic}")
            warnings.append(f"{key} was omitted. Requested study time was {row.hours:g}h.")
        elif not isclose(hours, row.hours, abs_tol=1e-8):
            warnings.append(f"{key} has {hours:g}h of study scheduled against {row.hours:g}h requested.")
        else:
            covered += 1
        days = {b.day for b in revisions[key]}
        last = max((b.day for b in study[key]), default=date.min)
        if len(days) != 2 or len(revisions[key]) != 2:
            warnings.append(f"{key} has {len(revisions[key])} of 2 planned revision sessions.")
        for block in revisions[key]:
            if not isclose(block.hours, REVISION_HOURS):
                warnings.append(f"{key} revision on {block.day} lasts {block.hours*60:g} minutes "
                                f"instead of {REVISION_HOURS*60:g}.")
        if days and not study[key]:
            warnings.append(f"{key} has revision scheduled without an initial study session.")
        elif any(day <= last for day in days):
            warnings.append(f"{key} has revision on or before its last study day ({last}).")

    for key in papers:
        if len(practice[key]) != 1 or not isclose(practice[key][0].hours, PRACTICE_HOURS):
            actual = sum(b.hours for b in practice[key])
            warnings.append(f"{key} practice totals {actual:g}h. The goal is one {PRACTICE_HOURS:g}h session.")

    required = sum(row.hours + 2 * REVISION_HOURS for row in tasks.values()) + len(papers) * PRACTICE_HOURS
    capacity = sum(limits.values())
    scheduled = sum(used.values())
    if scheduled > capacity + 1e-8:
        issues.append(f"Total capacity {capacity:g}h, scheduled {scheduled:g}h.")
    return Report(issues=issues, warnings=warnings, omitted=omitted[::-1], required=required,
                  scheduled=scheduled, capacity=capacity, covered=covered)
