"""Collect student files in memory. Course rows provide the file tags."""
from datetime import date, timedelta

import streamlit as st
from pydantic import ValidationError

from preppilot.setup import FILE_TYPES, Setup


def add_row(group: str) -> None:
    rows = st.session_state[group]
    rows.append(max(rows, default=-1) + 1)


def remove_row(group: str, row: int) -> None:
    st.session_state[group].remove(row)


def upload(file):
    if file is None:
        return None
    return {"name": file.name, "content": file.getvalue()}


def setup_form(on_practice=None) -> Setup | None:
    st.html("""<section class="focus welcome">
        <div><small>YOUR EXAM PLANNER</small><h1>Set up your revision</h1>
        Add your exam dates, course material and daily study hours.</div>
        <div class="steps">Upload &nbsp; &rarr; &nbsp; Check data &nbsp; &rarr; &nbsp; Plan</div>
    </section>""")
    st.session_state.setdefault("course_ids", [0])
    st.session_state.setdefault("day_ids", [])
    files, hours = st.columns([3, 2], gap="large")
    errors = []
    courses = []
    with files:
        st.subheader("Course files")
        st.caption("Use one datesheet for all exams. PDF, PPTX, PNG and JPEG are supported.")
        datesheet = st.file_uploader("Exam datesheet", type=FILE_TYPES, key="datesheet")
        if not datesheet:
            errors.append("Upload your exam datesheet.")
        for position, i in enumerate(st.session_state.course_ids, 1):
            with st.container(border=True):
                label, delete = st.columns([3, 1.4])
                label.subheader(f"Course {position}")
                if len(st.session_state.course_ids) > 1:
                    delete.button("Remove", key=f"remove_{i}", on_click=remove_row,
                                  args=("course_ids", i))
                name = st.text_input("Course name", key=f"course_{i}").strip()
                outline = st.file_uploader("Course outline", type=FILE_TYPES, key=f"outline_{i}")
                papers = st.file_uploader("Past papers (optional)", type=FILE_TYPES,
                                          accept_multiple_files=True, key=f"papers_{i}")
                if not name:
                    errors.append(f"Enter a name for course {position}.")
                if not outline:
                    errors.append(f"Upload the outline for {name or f'course {position}'}.")
                courses.append(dict(name=name, outline=upload(outline),
                                    past_papers=[upload(p) for p in papers]))
        st.button("Add course", icon=":material/add:", on_click=add_row, args=("course_ids",))
    with hours, st.container(border=True):
        st.subheader("Study hours")
        usual = st.number_input("Usual hours per day", 0.0, 24.0, value=None, step=0.5)
        if usual is None:
            errors.append("Enter your usual daily study hours.")
        st.caption("Set a different total for a specific day. Enter 0 for a day off.")
        overrides = {}
        for i in st.session_state.day_ids:
            day = st.date_input("Date", date.today() + timedelta(days=i), key=f"day_{i}")
            amount = st.number_input("Hours on this date", 0.0, 24.0, step=0.5, key=f"hours_{i}")
            if day in overrides:
                errors.append("Choose each date only once.")
            overrides[day] = amount
            st.button("Remove date", key=f"drop_{i}", on_click=remove_row, args=("day_ids", i))
        st.button("Add date", icon=":material/add:", on_click=add_row, args=("day_ids",))
    with hours, st.container(border=True):
        st.subheader("First time here?")
        st.caption("Open a sample plan starting today. Try approval and progress tracking without files or an API key.")
        st.button("Open practice draft", key="open_practice", on_click=on_practice,
                  icon=":material/play_circle:", width="stretch")
    submitted = st.button("Read my files", type="primary")
    if errors:
        st.session_state.pop("flow", None)
        if not submitted:
            return None
        for error in errors:
            st.error(error)
        return None
    try:
        current = Setup(as_of=date.today(), usual_hours=usual, overrides=overrides,
                     datesheet=upload(datesheet), courses=courses)
        previous = st.session_state.get("flow")
        if previous and current != previous.setup:
            if (current.courses, current.datesheet, current.as_of) != (
                    previous.setup.courses, previous.setup.datesheet, previous.setup.as_of):
                st.session_state.pop("flow", None)
            else:
                previous.setup = current
                return None
        if previous and previous.sources and current == previous.setup:
            return None
        return current if submitted else None
    except ValidationError as exc:
        st.session_state.pop("flow", None)
        if not submitted:
            return None
        for error in exc.errors(include_input=False):
            field = " / ".join(map(str, error["loc"]))
            st.error(f"{field} - {error['msg']}")
        return None
