"""The datesheet source controls and automatically saved exam details."""
from datetime import date, time
import re

import streamlit as st

from preppilot.agents.priority import rank_topics
from preppilot.agents.reader import DatesheetTranscript, read_datesheet_rows
from preppilot.models import RankingRequest
from preppilot.services.documents import SourceText
from preppilot.services.gemini import Gemini
from preppilot.ui.input_board import InputBoard, file_details, input_component, queue_files
from preppilot.ui.layout import describe_error, navigate
from preppilot.ui.setup import extract_setup
from preppilot.workflow.course_inputs import save_course_entries
from preppilot.workflow.exam_matching import latest_exams, match_exams

DATE_TYPES = ("pdf", "jpg", "jpeg", "png")


_sheet = input_component("datesheet", "calendar")


def updated_exams(work, edits, sources, earliest):
    exams = dict.fromkeys((course.name for course in work.course_entries), (None, None))
    exams.update(work.exam_details)
    exams.update(edits)
    if work.pending_courses is not None:
        entries = (course.model_copy(update={"exam_date": exams[course.name][0],
                                             "exam_time": exams[course.name][1]})
                   for course in work.course_entries)
        keep_pending = work.pending_exams is not None and any(day is None for day, _ in exams.values())
        base = work.model_copy(update={"verified": work.verified.model_copy(update={"as_of": earliest})})
        return save_course_entries(base, entries, sources=sources,
                                   pending_exams=exams if keep_pending else None)
    if any(day is None for day, _ in exams.values()):
        return work.model_copy(update={"pending_exams": exams, "sources": sources})
    request = work.verified.model_dump()
    request["as_of"] = earliest
    for course in request["courses"]:
        course["exam_date"], course["exam_time"] = exams[course["name"]]
    verified = RankingRequest.model_validate(request)
    return work.model_copy(update={"verified": verified, "sources": sources,
                                   "ranking": tuple(rank_topics(verified)), "pending_exams": None})


def save_exam_inputs(plans, key, work, approved, revision, updated):
    plans.save_inputs(key, approved.id if approved else None, revision, updated)
    if (not approved and work.pending_exams is not None and updated.pending_exams is None
            and updated.pending_courses is None):
        navigate("Schedule")


def remove_exam_rows(rows, links, courses, removed):
    attached = match_exams(courses, rows, links).linked
    discarded = {exam for course, exam in attached.items() if course in removed}
    return (tuple(exam for exam in rows if exam not in discarded),
            {course: exam for course, exam in links.items() if course not in removed})


def reset_datesheet(plans, key, work, approved, revision, draft):
    if work is not None:
        try:
            plans.clear_datesheet(key, approved.id if approved else None, revision, work)
        except ValueError as error:
            st.error(describe_error(error))
            return
    draft.files.pop("datesheet", None)
    draft.queued.pop("datesheet", None)
    draft.picker_versions["datesheet"] = draft.picker_versions.get("datesheet", 0) + 1
    draft.datesheet_issue = ""
    draft.datesheet_needs_review = False
    draft.extraction_sources = None
    draft.exam_rows = ()
    draft.confirmed_matches.clear()
    draft.manual_exams.clear()
    draft.datesheet_warnings = ()
    draft.flow = None
    draft.exams = {}
    draft.exams_confirmed = False
    draft.exams_revision += 1
    st.rerun()


def process_selection(draft, work):
    """Read the datesheet without depending on registered courses."""
    if "datesheet" not in draft.queued:
        return
    if not draft.queued["datesheet"]:
        draft.queued.pop("datesheet")
        return
    draft.refresh_files("datesheet")
    draft.picker_versions["datesheet"] = draft.picker_versions.get("datesheet", 0) + 1
    draft.datesheet_issue = ""
    draft.datesheet_needs_review = False
    draft.extraction_sources = None
    draft.exam_rows = ()
    draft.confirmed_matches.clear()
    draft.manual_exams.clear()
    draft.datesheet_warnings = ()
    draft.exams_revision += 1
    item = draft.files["datesheet"][0]

    if not work:
        draft.source_dirty = True
        draft.exams = {}
        draft.exams_confirmed = False
    if not item.error:
        read_exam_details(draft, item)


def read_exam_details(draft, item, *, confirmed_text=False):
    source = SourceText(name=item.name, role="datesheet", course=None, text=item.text)
    try:
        transcript = read_datesheet_rows(source, Gemini(DatesheetTranscript))
    except Exception as error:
        draft.datesheet_issue = (str(error) if isinstance(error, RuntimeError)
                                 else "Exam details could not be extracted. Approve the preview to try again.")
        draft.datesheet_needs_review = True
        return

    earliest = max(draft.day, date.today())
    rows = latest_exams(transcript.courses)
    draft.exam_rows = tuple(exam for exam in rows if exam.exam_date is None or exam.exam_date >= earliest)
    draft.exams_revision += 1
    draft.extraction_sources = None
    draft.datesheet_warnings = transcript.warnings
    if not rows:
        issue = "No exam entries could be read from the datesheet."
    elif not draft.exam_rows:
        issue = "All exam dates in this file have passed."
    else:
        issue = "" if confirmed_text else " ".join(transcript.warnings)
    draft.datesheet_issue = issue
    draft.datesheet_needs_review = bool(issue)


def stage_datesheet(plans, key, work, approved, revision, draft, earliest, source):
    names = tuple(course.name for course in work.course_entries)
    matched = draft.matched_exams(names, earliest)
    replacing = source != work.datesheet
    if not names:
        return
    updates = {name: details for name, details in matched.items() if details[0]}
    if not replacing:
        updates = {name: details for name, details in updates.items()
                   if not work.exam_details.get(name, (None, None))[0]}
    missing = [name for name in names if name not in updates] if replacing else []
    if missing:
        draft.datesheet_issue = (
            "Missing exam dates for " + ", ".join(missing) + ". "
            "Match or edit a listed exam, or select an updated datesheet."
        )
        return
    draft.datesheet_issue = ""

    sources = (source, *(existing for existing in work.sources if existing.role != "datesheet"))
    try:
        links = match_exams(names, draft.exam_rows, draft.confirmed_matches).linked
        updated = updated_exams(work, updates, sources, earliest).model_copy(update={
            "datesheet_rows": draft.exam_rows, "exam_links": links,
        })
        if updated != work:
            save_exam_inputs(plans, key, work, approved, revision, updated)
            st.rerun()
    except ValueError as error:
        draft.datesheet_issue = describe_error(error)


def exam_options(draft, names, existing):
    result = match_exams(names, draft.exam_rows, draft.confirmed_matches)
    if not result.unmatched:
        return []
    return [
        {"course": name, "choices": [
            {"name": exam.name, "day": exam.exam_date.isoformat() if exam.exam_date else None,
             "time": exam.exam_time.strftime("%H:%M") if exam.exam_time else "",
             "suggested": exam == result.suggestions.get(name)}
            for exam in result.unmatched
        ]}
        for name in names
        if name not in result.linked and name not in draft.manual_exams and name not in existing
    ]


def exam_edit(event, exams, earliest, allow_incomplete):
    """Change only the submitted field. A past date drops the attached exam."""
    name = event["name"]
    if name not in exams:
        raise ValueError("The exam list changed. Choose an exam again.")
    day, start = exams[name]
    value = event["value"].strip()
    if event["action"] == "date":
        day = date.fromisoformat(value) if value else None
        if day and day < earliest:
            return {}, {name}
        if not day and not allow_incomplete:
            raise ValueError(f"Enter an exam date on or after {earliest:%d %B %Y} for {name}.")
    else:
        if value and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
            value = "00:00"
        start = time.fromisoformat(value) if value else None
    return {name: (day, start)}, set()


def datesheet_view(plans, key, work, approved, revision, draft, *, recorded=False, baseline=None):
    board = InputBoard("datesheet", plans, key, work, approved, revision, baseline, recorded)
    action = board.event.get("action")
    rebuilding = bool(work and not approved and work.pending_exams is not None)
    earliest = max(draft.day, date.today()) if rebuilding else draft.day
    if not board.locked:
        if action in ("clear", "reject"):
            reset_datesheet(plans, key, work, approved, revision, draft)
        if action == "upload":
            try:
                queue_files(draft, "datesheet", board.event["files"], DATE_TYPES)
                process_selection(draft, work)
            except ValueError as error:
                board.error(describe_error(error))
        if action == "approve":
            item = next(iter(draft.files.get("datesheet", ())), None)
            if item and item.text:
                read_exam_details(draft, item, confirmed_text=True)
        if work is None:
            extract_setup(draft)

    selected = next(iter(draft.files.get("datesheet", ())), None)
    source = (SourceText(name=selected.name, role="datesheet", course=None, text=selected.text)
              if selected and selected.text else None)
    provisional = work is None
    names = tuple(course.name for course in work.course_entries) if work else tuple(
        name for name in draft.names.values() if name
    )
    replacing = bool(work and source and source != work.datesheet)
    working_match = bool(source and (
        (replacing and (not draft.datesheet_needs_review or draft.datesheet_warnings))
        or (draft.exam_rows and (provisional or replacing
                                 or any(not work.exam_details.get(name, (None, None))[0] for name in names)))
    ))
    if working_match and work and not board.locked and not draft.datesheet_needs_review:
        stage_datesheet(plans, key, work, approved, revision, draft, earliest, source)

    exams = {name: details for name, details in work.exam_details.items() if details != (None, None)} if work else {}
    if working_match and names:
        matched = draft.matched_exams(names, earliest)
        exams = matched | exams if work and source == work.datesheet else matched
    raw_entries = bool(selected and not names and draft.exam_rows)
    if raw_entries:
        exams = {exam.name: (exam.exam_date, exam.exam_time) for exam in draft.exam_rows}
    has_exam_details = any(day is not None or start is not None for day, start in exams.values())
    can_clear = bool(approved or selected or has_exam_details)
    existing = {name for name, (day, _) in work.exam_details.items() if day} if (
        work and source == work.datesheet
    ) else set()
    options = exam_options(draft, names, existing) if working_match and not board.locked else []
    if action == "match":
        name = board.event["name"]
        if any(option["course"] == name for option in options):
            choice = next((exam for exam in match_exams(names, draft.exam_rows, draft.confirmed_matches).unmatched
                           if exam.name == board.event["exam"]), None)
            if choice:
                draft.confirmed_matches[name] = choice
                if provisional:
                    draft.source_dirty = True
                st.rerun()
        board.error("The datesheet changed. Choose the exam again.")

    if action in ("date", "time"):
        try:
            updates, removed = exam_edit(
                board.event, exams, max(earliest, date.today()),
                working_match or provisional or rebuilding or bool(work and work.pending_courses is not None),
            )
            if updates or removed:
                if raw_entries:
                    draft.exam_rows = tuple(
                        exam.model_copy(update={"exam_date": updates[exam.name][0],
                                                "exam_time": updates[exam.name][1]})
                        if exam.name in updates else exam for exam in draft.exam_rows
                        if exam.name not in removed
                    )
                    draft.source_dirty = True
                elif provisional or (working_match and replacing):
                    draft.exam_rows, draft.confirmed_matches = remove_exam_rows(
                        draft.exam_rows, draft.confirmed_matches, names, removed,
                    )
                    for name in removed:
                        draft.manual_exams.pop(name, None)
                    draft.manual_exams.update(updates)
                    if provisional:
                        draft.source_dirty = True
                else:
                    updated = updated_exams(work, updates | dict.fromkeys(removed, (None, None)), work.sources, earliest)
                    if removed:
                        rows, links = remove_exam_rows(work.datesheet_rows, work.exam_links, names, removed)
                        updated = updated.model_copy(update={"datesheet_rows": rows, "exam_links": links})
                    if updated != work:
                        save_exam_inputs(plans, key, work, approved, revision, updated)
                draft.exams_revision += 1
                st.rerun()
        except ValueError as error:
            board.error(describe_error(error))

    ordered = sorted(exams.items(), key=lambda pair: (pair[1][0] is None, pair[1][0],
                                                      pair[1][1] is None, pair[1][1], pair[0]))
    items = [{"name": name, "day": day.isoformat() if day else None,
              "time": start.strftime("%H:%M") if start else "", "palette": i % 3}
             for i, (name, (day, start)) in enumerate(ordered)]
    board.render(_sheet, exams=items, matches=options, extensions=list(DATE_TYPES),
                 today=(draft.day if recorded else date.today()).isoformat(),
                 canClear=can_clear, file=file_details(selected), issue=draft.datesheet_issue)
