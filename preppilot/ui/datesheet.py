"""The datesheet source controls and automatically saved exam details."""
from datetime import date, time
from functools import partial
from html import escape
import re

import pandas as pd
import pyarrow as pa
import streamlit as st

from preppilot.agents.priority import rank_topics
from preppilot.agents.reader import DatesheetTranscript, read_datesheet_rows
from preppilot.models import RankingRequest
from preppilot.services.documents import SourceText
from preppilot.services.gemini import Gemini
from preppilot.ui.layout import badge, describe_error, navigate, panel_empty, table
from preppilot.ui.setup import extract_setup
from preppilot.workflow.course_inputs import save_course_entries
from preppilot.workflow.exam_matching import latest_exams, match_exams

DATE_TYPES = ("pdf", "jpg", "jpeg", "png")


@st.dialog("Datesheet preview")
def datesheet_preview(item, draft, reject):
    issue = draft.datesheet_issue
    st.subheader(item.name, anchor=False)
    if item.error:
        badge("Unreadable", "red")
    elif issue:
        badge("Extraction needs attention", "red")
    else:
        badge("Text ready", "green")

    with st.container(height=240, border=True, key="datesheet_preview_text"):
        if message := item.error or issue:
            st.caption(message)
        if item.text:
            st.html(f'<pre class="pp-preview">{escape(item.text)}</pre>')
        elif not message:
            st.caption("No readable text.")
    if reject and (item.error or issue):
        with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
            if st.button("Reject", key="datesheet_preview_reject"):
                reject()
            if st.button("Approve", key="datesheet_preview_approve", type="primary", disabled=not item.text,
                         help="Send the previewed text to Gemini for exam extraction."):
                with st.spinner("Reading exam details…"):
                    read_exam_details(draft, item, confirmed_text=True)
                st.rerun()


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


def exam_matches(draft, names, prefix, *, provisional, existing=()):
    result = match_exams(names, draft.exam_rows, draft.confirmed_matches)
    missing = [name for name in names
               if name not in result.linked and name not in draft.manual_exams and name not in existing]
    if not missing:
        return
    st.caption("Match datesheet entries to your courses.")
    for name in missing:
        if not result.unmatched:
            break
        suggested = result.suggestions.get(name)
        choices = [None, *result.unmatched]

        def label(exam):
            if exam is None:
                return "Choose an exam"
            when = exam.exam_date.strftime("%d %b %Y") if exam.exam_date else "Unknown date"
            start = exam.exam_time.strftime("%H:%M") if exam.exam_time else "Unknown time"
            return f"{exam.name} / {when} / {start}" + (" (suggested)" if exam == suggested else "")

        exam = st.selectbox(f"Exam for {name}", choices, format_func=label,
                            key=f"{prefix}:match:{name}")
        if exam:
            draft.confirmed_matches[name] = exam
            if provisional:
                draft.source_dirty = True
            st.rerun()


def exam_table(exams, editor_key, *, recorded, earliest, allow_incomplete):
    if not exams:
        panel_empty("pp-datesheet-art", "No exam details",
                    "Select a datesheet to fill in your exam dates and start times.")
        return {}, set()
    if recorded:
        table(("Course", "Exam date", "Start time"), [
            (name, day.strftime("%d %B %Y") if day else "Unknown", start.strftime("%H:%M") if start else "Unknown")
            for name, (day, start) in exams.items()
        ])
        return {}, set()
    frame = pd.DataFrame({
        "Course": list(exams),
        "Exam date": pd.array([day for day, _ in exams.values()], dtype=pd.ArrowDtype(pa.date32())),
        "Start time": pd.array([start.strftime("%H:%M") if start else None for _, start in exams.values()],
                               dtype="string"),
    })
    edited = st.data_editor(
        frame, key=editor_key, hide_index=True, disabled=["Course"],
        column_config={
            "Exam date": st.column_config.DateColumn(format="DD MMMM YYYY"),
            "Start time": st.column_config.TextColumn(help="Use 24-hour HH:MM format. Leave unknown times blank."),
        },
    )
    if edited.equals(frame):
        return {}, set()
    updates = {}
    removed = set()
    for name, day, start in edited.itertuples(index=False, name=None):
        previous_day, _ = exams[name]
        day = None if pd.isna(day) else pd.Timestamp(day).date()
        if day != previous_day and day is not None and day < earliest:
            removed.add(name)
            continue
        if day != previous_day and day is None and not allow_incomplete:
            raise ValueError(f"Enter an exam date on or after {earliest:%d %B %Y} for {name}.")
        start = start.strip() if pd.notna(start) else ""
        invalid_time = bool(start and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start))
        start_time = time.fromisoformat("00:00" if invalid_time else start) if start else None
        if invalid_time or (day, start_time) != exams[name]:
            updates[name] = (day, start_time)
    return updates, removed


def datesheet_view(plans, key, work, approved, revision, draft, *, recorded=False):
    locked = recorded or bool(work and work.practice)
    rebuilding = bool(work and not approved and work.pending_exams is not None)
    earliest = max(draft.day, date.today()) if rebuilding else draft.day
    if not locked:
        process_selection(draft, work)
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
    if working_match and work and not draft.datesheet_needs_review:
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
    prefix = f"datesheet:{key}"
    clear_datesheet = partial(reset_datesheet, plans, key, work, approved, revision, draft)
    with st.container(border=True, key="panel_datesheet_exams"):
        title, actions = st.columns([1, 2], vertical_alignment="center")
        title.subheader("Exams Datesheet", anchor=False)
        with actions, st.container(horizontal=True, horizontal_alignment="right",
                                   vertical_alignment="center", gap="small"):
            if not locked:
                with st.popover("Select Datesheet", icon=":material/upload_file:"):
                    picker = f"{prefix}:upload:{draft.picker_versions.get('datesheet', 0)}"
                    st.file_uploader("Datesheet", type=DATE_TYPES, key=picker, label_visibility="collapsed",
                                     on_change=draft.collect, args=("datesheet", picker))
            preview_key = "datesheet_preview_failed" if selected and (selected.error or draft.datesheet_issue) else "datesheet_preview"
            with st.container(key=preview_key, width="content"):
                if st.button("Preview", icon=":material/visibility:", key="datesheet_preview_button",
                             disabled=selected is None):
                    datesheet_preview(selected, draft, clear_datesheet if not locked else None)
            if not locked:
                with st.container(key="datesheet_clear_action", width="content"):
                    clear = st.button("Clear datesheet", icon=":material/delete_outline:", key="datesheet_clear",
                                      help="Clear the datesheet, exam details, and the active schedule",
                                      disabled=not can_clear)
                if clear:
                    clear_datesheet()
        if working_match and names:
            existing = {name for name, (day, _) in work.exam_details.items() if day} if (
                work and source == work.datesheet
            ) else ()
            exam_matches(draft, names, prefix, provisional=provisional, existing=existing)
        try:
            updates, removed = exam_table(
                exams, f"{prefix}:exams:{revision}:{draft.exams_revision}",
                recorded=recorded, earliest=max(earliest, date.today()),
                allow_incomplete=working_match or provisional or rebuilding or bool(work and work.pending_courses is not None),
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
            st.error(describe_error(error))
