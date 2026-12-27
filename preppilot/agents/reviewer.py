"""Independent arithmetic and calendar checks. No LLM calls."""
from collections import defaultdict
from datetime import date
from math import isclose

from preppilot.agents.scheduler import (
    Draft, PRACTICE_HOURS, REVISION_HOURS, calendar, exams, topics, revision_window,
)
from preppilot.models import Record
from preppilot.storage import Workspace


class Report(Record):
    issues: tuple[str, ...]
    omitted: tuple[str, ...]
    required: float
    scheduled: float
    capacity: float
    covered: int

    @property
    def passed(self) -> bool:
        return not self.issues


def bottlenecks(work: Workspace) -> list[str]:
    """Necessary conditions only. Passing these checks does not prove feasibility."""
    limits = calendar(work)
    cutoffs = {}
    for course in work.verified.courses:
        window = revision_window(work, course.exam_date)
        cutoffs[course.name] = window[0] if len(window) == 2 else work.verified.as_of
    problems = []
    for cutoff in sorted(set(cutoffs.values())):
        due = [row for row in work.ranking if cutoffs[row.course] <= cutoff]
        need = sum(row.hours for row in due)
        free = sum(hours for day, hours in limits.items() if day < cutoff)
        if need <= free + 1e-8:
            continue
        deficit = need - free
        candidates = []
        for row in reversed(due):
            candidates.append(f"{row.course} / {row.topic}")
            deficit -= row.hours
            if deficit <= 1e-8:
                break
        problems.append(f"Study before {cutoff} needs {need:g}h but only {free:g}h fit "
                        f"with two later revision days. Lowest-priority topics to reconsider: "
                        + ", ".join(candidates))
    return problems


def review(work: Workspace, draft: Draft) -> Report:
    limits = calendar(work)
    tasks, papers = topics(work), exams(work)
    deadlines = {c.name: c.exam_date for c in papers.values()}
    study = defaultdict(list)
    revisions = defaultdict(list)
    practice = defaultdict(list)
    used = defaultdict(float)
    issues = bottlenecks(work)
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
        if not isclose(hours, row.hours):
            issues.append(f"{key} needs {row.hours:g}h study, found {hours:g}h.")
        else:
            covered += 1
        days = {b.day for b in revisions[key]}
        last = max((b.day for b in study[key]), default=date.min)
        deadline = deadlines[row.course]
        if (len(days) != 2 or len(revisions[key]) != 2 or
                any(not isclose(b.hours, REVISION_HOURS) for b in revisions[key]) or
                any(day <= last or day >= deadline for day in days)):
            available = [str(d) for d, h in limits.items() if d < deadline and h >= REVISION_HOURS]
            hint = (f"Finish study before {available[-2]}. Last possible revision dates "
                    f"{available[-2]} and {available[-1]}." if len(available) >= 2
                    else "Too few available revision days.")
            issues.append(f"{key} needs two {REVISION_HOURS:g}h revisions on separate days "
                          f"after study and before {deadline}. {hint}")

    for key, course in papers.items():
        if len(practice[key]) != 1 or not isclose(practice[key][0].hours, PRACTICE_HOURS):
            issues.append(f"Schedule one {PRACTICE_HOURS:g}h practice for {key} before {course.exam_date}.")

    required = sum(row.hours + 2 * REVISION_HOURS for row in tasks.values()) + len(papers) * PRACTICE_HOURS
    capacity = sum(limits.values())
    scheduled = sum(used.values())
    if max(required, scheduled) > capacity + 1e-8:
        issues.append(f"Total capacity {capacity:g}h, required {required:g}h, scheduled {scheduled:g}h.")
    if issues:
        spare = [f"{d} ({h-used[d]:g}h)" for d, h in limits.items() if h > used[d] + 1e-8]
        if spare:
            issues.append("Spare capacity in this draft: " + ", ".join(spare))
    return Report(issues=issues, omitted=omitted[::-1], required=required, scheduled=scheduled,
                  capacity=capacity, covered=covered)
