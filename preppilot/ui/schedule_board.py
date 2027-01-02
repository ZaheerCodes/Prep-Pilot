"""Streamlit bridge for the interactive Schedule screen."""
from datetime import date
import re
from pathlib import Path

import streamlit as st
from streamlit.components.v2 import component

from preppilot.agents.scheduler import exams, topics


_ASSETS = Path(__file__).with_name("schedule")
UPDATE_DIALOG_JS = Path(__file__).with_name("update_dialog.js").read_text(encoding="utf-8")
_board = component(
    "preppilot_schedule",
    html=(_ASSETS / "artwork.svg").read_text(encoding="utf-8") + '<div id="schedule"></div>',
    css=(_ASSETS / "board.css").read_text(encoding="utf-8"),
    js=UPDATE_DIALOG_JS + "\n" + (_ASSETS / "board.js").read_text(encoding="utf-8"),
)


def _sessions(work, blocks, marks):
    """Keep the original draft index for check-ins, even when grouped or sorted."""
    ranked, papers = topics(work), exams(work)
    for index, block in enumerate(blocks):
        row = ranked.get(block.task)
        yield {
            "id": index, "day": block.day.isoformat(), "kind": block.kind,
            "course": row.course if row else papers[block.task].name,
            "title": row.topic if row else "Past paper",
            "minutes": block.hours * 60, "status": marks.get(block),
        }


def _change_details(changes, staged):
    for title, previous, current in changes:
        icon = "book"
        if previous == "None" and current == "Course added":
            course = next((c for c in staged.course_entries if c.name == title), None)
            if not course:
                yield {"title": title, "before": previous, "after": current, "icon": icon}
                continue
            count = len(course.topics)
            detail = f"{title} · {count} {'topic' if count == 1 else 'topics'}"
            day, start = staged.exam_details.get(title, (None, None))
            if day:
                detail += f" · Exam {day:%d %b}"
                if start:
                    detail += " at " + start.strftime("%I:%M %p").lstrip("0")
            title, previous, current = "Course added", "", detail
        elif previous == "None" and current == "Topic added":
            title, previous, current = "Topic added", "", title
        elif current == "Removed" and previous in ("Course", "Topic"):
            title, previous, current = f"{previous} removed", "", title
        elif title.endswith((" exam date", " exam time")) or title == "Datesheet file":
            icon = "calendar"
        elif title.startswith(("Usual study hours", "Study hours on ")) or title.endswith(" study estimate"):
            icon = "clock"
        elif current == "Not studied":
            icon = "missed"
        if title.endswith(" weakness"):
            title = title.removesuffix(" weakness") + " difficulty"
        elif title.endswith(" marks"):
            title = title.removesuffix(" marks") + " paper weight"
        yield {"title": title, "before": previous, "after": current, "icon": icon}


def format_issue(work, issue):
    names = {key: f"{row.topic} ({row.course})" for key, row in topics(work).items()}
    names.update({key: course.name for key, course in exams(work).items()})
    return re.sub(r"\b[TP]\d+\b", lambda match: names.get(match[0], match[0]), issue)


def schedule_report(work, proposal, message=""):
    """Keep the report tied to the inputs used for this attempt."""
    report = proposal.final.report if proposal else None
    attempts = len(proposal.rounds) if proposal else 0
    if message or not report or not report.passed:
        errors = [message] if message else list(report.issues) if report else []
        if not errors:
            errors = ["The scheduler did not return a usable plan. Try again or check your connection."]
        return dict(failed=True, attempts=attempts,
                    details=[format_issue(work, error) for error in errors])
    if not report.warnings:
        return None
    blocks = proposal.final.draft.sessions
    tasks, papers = topics(work), exams(work)
    study = [b for b in blocks if b.kind == "study"]
    return dict(
        failed=False, details=[format_issue(work, warning) for warning in report.warnings],
        requested=sum(row.hours for row in tasks.values()),
        allocated=sum(b.hours for b in study),
        topics=len(tasks), included=len({b.task for b in study}),
        full=sum(sum(b.hours for b in study if b.task == k) >= row.hours - 1e-8
                 for k, row in tasks.items()),
        revisions=sum(b.kind == "revision" for b in blocks),
        practice=len({b.task for b in blocks if b.kind == "practice"}), courses=len(papers),
    )


def schedule_board(key, version, work, *, plans=None, staged=None, revision=0, missed=(),
                   changes=(), blockers=(), busy=None, failure=None, empty="", report=None):
    """Navigation stays in the browser. Only check-ins and decisions go to Python."""
    today = date.today()
    state = st.session_state
    board_key = f"schedule_board:{key}:{version.id if version else 'empty'}"
    blocks = version.proposal.final.draft.sessions if version else ()
    marks = plans.progress(version.id) if plans and version else {}
    courses = sorted(work.verified.courses, key=lambda c: (
        c.exam_date, c.exam_time is None, c.exam_time, c.name
    )) if version else []

    def check_in():
        state.view_revision += 1
        event = state[board_key].get("checkin")
        if not plans or not version or not isinstance(event, dict):
            return
        index, status = event.get("id"), event.get("status")
        if type(index) is not int or not 0 <= index < len(blocks) or status not in ("Studied", "Not studied"):
            return
        state.schedule_checked_day = blocks[index].day.isoformat()
        try:
            plans.mark(version.id, blocks[index], status, date.today())
        except ValueError as error:
            state.workspace_error = str(error)

    def request_change():
        state.view_revision += 1
        decision = state[board_key].get("decision")
        if decision == "retry" and not version and report and report["failed"]:
            state.schedule_retry_request = (key, revision)
        elif plans and changes and decision in ("apply", "discard"):
            # Bind the decision to the exact inputs and misses that were shown.
            state.schedule_request = (version.id, revision, missed, decision)

    payload = {
        "key": board_key, "viewRevision": state.view_revision, "today": today.isoformat(), "readOnly": plans is None,
        "checkedDay": state.pop("schedule_checked_day", None),
        "overview": state.pop("schedule_overview", None) == key and version is not None,
        "report": report or (schedule_report(work, version.proposal) if version else None),
        "empty": empty, "busy": busy, "failure": failure, "blockers": blockers,
        "clear": bool(staged and staged.pending_courses == ()),
        "notice": state.pop("workspace_notice", ""), "error": state.pop("workspace_error", ""),
        "sessions": list(_sessions(work, blocks, marks)) if version else [],
        "exams": [{"name": c.name, "day": c.exam_date.isoformat(),
                   "time": c.exam_time.strftime("%I:%M %p").lstrip("0") if c.exam_time else ""}
                  for c in courses],
        "changes": list(_change_details(changes, staged)),
    }
    _board(data=payload, key=board_key, on_checkin_change=check_in, on_decision_change=request_change)
