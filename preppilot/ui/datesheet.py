"""The datesheet source controls and automatically saved exam details."""
from datetime import date, time
from html import escape
import re

import pandas as pd
import streamlit as st

from preppilot.agents.priority import rank_topics
from preppilot.agents.reader import DatesheetTranscript, read_datesheet_rows
from preppilot.models import RankingRequest
from preppilot.services.documents import SourceText
from preppilot.services.gemini import Gemini
from preppilot.setup import FILE_TYPES
from preppilot.ui.layout import badge, describe_error, panel_empty, table
from preppilot.ui.setup import extract_setup
from preppilot.workflow.course_inputs import save_course_entries
from preppilot.workflow.exam_matching import match_exams


@st.dialog("Datesheet preview")
def datesheet_preview(item, issue):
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


def process_selection(draft, work, approved):
    """Read the datesheet without depending on registered courses."""
    if "datesheet" not in draft.queued:
        return
    if not draft.queued["datesheet"]:
        draft.queued.pop("datesheet")
        return
    draft.refresh_files("datesheet")
    draft.picker_versions["datesheet"] = draft.picker_versions.get("datesheet", 0) + 1
    draft.datesheet_issue = ""
    draft.extraction_sources = None
    draft.exam_rows = ()
    draft.confirmed_matches.clear()
    draft.manual_exams.clear()
    draft.datesheet_warnings = ()
    item = draft.files["datesheet"][0]

    if not work or (draft.source_dirty and not approved):
        draft.source_dirty = True
    if item.error:
        return
    source = SourceText(name=item.name, role="datesheet", course=None, text=item.text)
    try:
        transcript = read_datesheet_rows(source, Gemini(DatesheetTranscript))
    except Exception as error:
        draft.datesheet_issue = (str(error) if isinstance(error, RuntimeError)
                                 else "Exam details could not be extracted. Select the file again to retry.")
        return

    draft.exam_rows = transcript.courses
    draft.datesheet_warnings = transcript.warnings
    if not draft.exam_rows:
        draft.datesheet_issue = "No exam entries could be read from the datesheet."


def stage_datesheet(plans, key, work, approved, revision, draft, earliest, source):
    names = tuple(course.name for course in work.course_entries)
    matched = draft.matched_exams(names, earliest)
    replacing = source != work.datesheet
    if not names:
        return
    updates = {name: details for name, details in matched.items() if details[0]}
    if not replacing:
        updates = {name: details for name, details in updates.items() if not work.exam_details.get(name, (None, None))[0]
                   or name in draft.manual_exams}
    missing = [name for name in names if name not in updates] if replacing else []
    if missing:
        draft.datesheet_issue = (
            "Enter or check the exam dates for " + ", ".join(missing) + ". "
            "The new file did not provide usable dates for these courses."
        )
        return
    else:
        draft.datesheet_issue = " ".join(draft.datesheet_warnings)

    sources = (source, *(existing for existing in work.sources if existing.role != "datesheet"))
    try:
        links = match_exams(names, draft.exam_rows, draft.confirmed_matches).linked
        updated = updated_exams(work, updates, sources, earliest).model_copy(update={
            "datesheet_rows": draft.exam_rows, "exam_links": links,
        })
        if updated != work:
            plans.save_inputs(key, approved.id if approved else None, revision, updated)
            if not approved and work.pending_exams is not None and updated.pending_exams is None:
                st.session_state.workspace_notice = "Datesheet read."
            st.rerun()
    except ValueError as error:
        draft.datesheet_issue = describe_error(error)


def exam_matches(draft, names, prefix, *, provisional, existing=()):
    result = match_exams(names, draft.exam_rows, draft.confirmed_matches)
    missing = [name for name in names
               if name not in result.linked and name not in draft.manual_exams and name not in existing]
    if not missing:
        return
    st.caption("Match datesheet entries to your courses or enter the dates manually.")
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
        return None
    if recorded:
        table(("Course", "Exam date", "Start time"), [
            (name, day.strftime("%d %B %Y"), start.strftime("%H:%M") if start else "Unknown")
            for name, (day, start) in exams.items()
        ])
        return None
    frame = pd.DataFrame([
        (name, pd.Timestamp(day) if day else pd.NaT, start.strftime("%H:%M") if start else None)
        for name, (day, start) in exams.items()
    ], columns=["Course", "Exam date", "Start time"]).astype({"Start time": "string"})
    edited = st.data_editor(
        frame, key=editor_key, hide_index=True, disabled=["Course"],
        column_config={
            "Exam date": st.column_config.DateColumn(format="DD MMMM YYYY"),
            "Start time": st.column_config.TextColumn(help="Use 24-hour HH:MM format. Leave unknown times blank."),
        },
    )
    if edited.equals(frame):
        return None
    updates = {}
    for name, day, start in edited.itertuples(index=False, name=None):
        previous_day, previous_time = exams[name]
        day = None if pd.isna(day) else pd.Timestamp(day).date()
        if (day is None and not allow_incomplete) or (day is not None and day < earliest):
            raise ValueError(f"Enter an exam date on or after {earliest:%d %B %Y} for {name}.")
        start = start.strip() if pd.notna(start) else ""
        if start and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start):
            raise ValueError(f"Use HH:MM for the {name} start time.")
        if start != (previous_time.strftime("%H:%M") if previous_time else ""):
            previous_time = time.fromisoformat(start) if start else None
        if (day, previous_time) != exams[name]:
            updates[name] = (day, previous_time)
    return updates


def datesheet_view(plans, key, work, approved, revision, draft, *, recorded=False):
    locked = recorded or bool(work and work.practice)
    rebuilding = bool(work and not approved and work.pending_exams is not None)
    earliest = max(draft.day, date.today()) if rebuilding else draft.day
    if not locked:
        process_selection(draft, work, approved)
        if work is None:
            extract_setup(draft)

    selected = next(iter(draft.files.get("datesheet", ())), None)
    source = (SourceText(name=selected.name, role="datesheet", course=None, text=selected.text)
              if selected and selected.text else None)
    provisional = work is None
    names = tuple(course.name for course in work.course_entries) if work else tuple(
        name for name in draft.names.values() if name
    )
    working_match = bool(draft.exam_rows and source and (
        provisional or source != work.datesheet or any(not work.exam_details.get(name, (None, None))[0] for name in names)
    ))
    if working_match and work and not provisional:
        stage_datesheet(plans, key, work, approved, revision, draft, earliest, source)

    exams = work.exam_details if work and not provisional else {}
    if working_match and names:
        matched = draft.matched_exams(names, earliest)
        if work and source == work.datesheet:
            matched = {name: details for name, details in matched.items() if not exams.get(name, (None, None))[0]}
        else:
            exams = {}
        exams = dict.fromkeys(names, (None, None)) | exams | matched
    elif provisional:
        exams = draft.exams
    has_exam_details = any(day is not None or start is not None for day, start in exams.values())
    can_clear = bool(approved or selected or has_exam_details)
    prefix = f"datesheet:{key}"
    with st.container(border=True, key="panel_datesheet_exams"):
        title, actions = st.columns([1, 2], vertical_alignment="center")
        title.subheader("Exam details", anchor=False)
        with actions, st.container(horizontal=True, horizontal_alignment="right",
                                   vertical_alignment="center", gap="small"):
            if not locked:
                with st.popover("Select Datesheet", icon=":material/upload_file:"):
                    picker = f"{prefix}:upload:{draft.picker_versions.get('datesheet', 0)}"
                    st.file_uploader("Datesheet", type=FILE_TYPES, key=picker, label_visibility="collapsed",
                                     on_change=draft.collect, args=("datesheet", picker))
            preview_key = "datesheet_preview_failed" if selected and (selected.error or draft.datesheet_issue) else "datesheet_preview"
            with st.container(key=preview_key, width="content"):
                if st.button("Preview", icon=":material/visibility:", key="datesheet_preview_button",
                             disabled=selected is None):
                    datesheet_preview(selected, draft.datesheet_issue)
            if not locked:
                with st.container(key="datesheet_clear_action", width="content"):
                    clear = st.button("Clear datesheet", icon=":material/delete_outline:", key="datesheet_clear",
                                      help="Clear the datesheet, exam details, and the active schedule",
                                      disabled=not can_clear)
                if clear:
                    reset_datesheet(plans, key, work, approved, revision, draft)
        if working_match and names:
            existing = {name for name, (day, _) in work.exam_details.items() if day} if (
                work and source == work.datesheet
            ) else ()
            exam_matches(draft, names, prefix, provisional=provisional, existing=existing)
        if draft.exam_rows and selected and not names:
            table(("Course", "Exam date", "Start time"), [
                (exam.name, exam.exam_date.strftime("%d %B %Y") if exam.exam_date else "Unknown",
                 exam.exam_time.strftime("%H:%M") if exam.exam_time else "Unknown")
                for exam in draft.exam_rows
            ])
            return
        try:
            show_exams = selected or has_exam_details or recorded or bool(work and work.pending_courses and not rebuilding)
            updates = exam_table(exams if show_exams else {},
                                 f"{prefix}:exams:{revision}:{draft.exams_revision}",
                                 recorded=recorded, earliest=earliest,
                                 allow_incomplete=working_match or provisional or rebuilding or
                                 bool(work and work.pending_courses is not None))
            if updates:
                if working_match or provisional:
                    draft.manual_exams.update(updates)
                    draft.exams.update(updates)
                    draft.exams_confirmed = all(day is not None for day, _ in draft.exams.values())
                    draft.exams_revision += 1
                    if provisional:
                        draft.source_dirty = True
                else:
                    updated = updated_exams(work, updates, work.sources, earliest)
                    plans.save_inputs(key, approved.id if approved else None, revision, updated)
                    if rebuilding and updated.pending_exams is None:
                        st.session_state.workspace_notice = "Exam details saved."
                st.rerun()
        except ValueError as error:
            st.error(describe_error(error))
