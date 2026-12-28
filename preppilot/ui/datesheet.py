"""Datesheet source, extraction and exam verification."""
from datetime import time

import pandas as pd
import streamlit as st

from preppilot.agents.priority import rank_topics
from preppilot.models import RankingRequest
from preppilot.ui.layout import describe_error, nav_button, table
from preppilot.ui.setup import extract, upload_row


def datesheet_view(plans, key, work, approved, revision, draft, *, recorded=False):
    pending_extraction = draft.flow and not draft.flow.verified
    exams = (draft.exams if pending_extraction else
             {c.name: (c.exam_date, c.exam_time) for c in work.verified.courses} if work else {})
    prefix = f"datesheet:{key}:{approved.id if approved else 0}:{revision}"
    with st.container(border=True, key="panel_datesheet_source"):
        st.subheader("Datesheet source")
        upload_row(draft, prefix, "datesheet", "Exam file", saved=bool(work and not work.practice),
                   disabled=bool(approved or recorded))
    with st.container(border=True, key="panel_datesheet_exams"):
        st.subheader("Exam details")
        if not exams:
            table(("Course", "Exam date", "Start time"), [],
                  empty="Exam details will appear here after extraction.")
        elif recorded:
            table(("Course", "Exam date", "Start time"), [
                (name, day.strftime("%d %B %Y"), start.strftime("%H:%M") if start else "Unknown")
                for name, (day, start) in exams.items()
            ])
        else:
            st.caption("Check each course against the source. Leave an unknown start time blank.")
            frame = pd.DataFrame([
                (name, pd.Timestamp(day) if day else pd.NaT, start.strftime("%H:%M") if start else None)
                for name, (day, start) in exams.items()
            ], columns=["Course", "Exam date", "Start time"]).astype({"Start time": "string"})
            editor_key = f"{prefix}:exams:{id(draft.flow) if pending_extraction else 'saved'}"
            edited = st.data_editor(frame, key=editor_key, hide_index=True, disabled=["Course"],
                                    column_config={
                                        "Exam date": st.column_config.DateColumn(format="DD MMMM YYYY"),
                                        "Start time": st.column_config.TextColumn(help="Use 24-hour HH:MM format"),
                                    })

    if recorded:
        return
    if not approved:
        setup, issues = draft.build()
        label = "Extract again" if draft.flow or work else "Extract exam data"
        with st.container(border=True, key="panel_datesheet_extraction"):
            note, link, action = st.columns([3.3, 1.5, 1.35], vertical_alignment="center")
            if setup:
                note.caption("Course materials are ready. Extraction uses Gemini to read exam dates, topics and marks.")
            else:
                note.caption("Extraction needs a readable datesheet and one outline per course.")
            with link:
                nav_button("Materials & hours", "Materials & hours", key="datesheet_materials")
            if action.button(label, key="extract", disabled=setup is None,
                             type="primary" if not exams else "secondary"):
                extract(draft, setup)
            if issues:
                with st.expander("Files that need attention", expanded=draft.source_dirty):
                    for issue in dict.fromkeys(issues):
                        st.write(issue)
    if not exams:
        return

    with st.container(border=True, key="panel_datesheet_save"):
        note, link, action = st.columns([3.3, 1.25, 1.55], vertical_alignment="center")
        note.caption("Saved exam details apply to the next draft.")
        with link:
            nav_button("Review topics", "Topics", key="open_topics",
                       disabled=bool(draft.source_dirty or (pending_extraction and not draft.exams_confirmed)))
        if action.button("Save exam details", key="save_exams", type="primary", disabled=draft.source_dirty):
            try:
                updated = {}
                for name, day, start in edited.itertuples(index=False, name=None):
                    if pd.isna(day) or day.date() < draft.day:
                        raise ValueError(f"Enter an exam date on or after {draft.day:%d %B %Y} for {name}.")
                    try:
                        start = time.fromisoformat(start.strip()) if pd.notna(start) and start.strip() else None
                        if start and (start.tzinfo or start.second or start.microsecond):
                            raise ValueError
                    except ValueError:
                        raise ValueError(f"Use HH:MM for the {name} start time.") from None
                    updated[name] = day.date(), start
                if pending_extraction:
                    draft.exams = updated
                    draft.exams_confirmed = True
                elif updated != exams:
                    data = work.verified.model_dump()
                    for course in data["courses"]:
                        course["exam_date"], course["exam_time"] = updated[course["name"]]
                    verified = RankingRequest.model_validate(data)
                    updated_work = work.model_copy(update={"verified": verified,
                                                           "ranking": tuple(rank_topics(verified))})
                    plans.save_inputs(key, approved.id if approved else None, revision, updated_work)
                st.session_state.workspace_notice = "Exam details saved for the next draft."
                st.rerun()
            except ValueError as error:
                st.error(describe_error(error))
