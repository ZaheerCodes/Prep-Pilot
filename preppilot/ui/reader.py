"""Topic verification, ratings and estimates in a single editable table."""
from dataclasses import dataclass, replace

import pandas as pd
import streamlit as st

from preppilot.agents.priority import rank_topics
from preppilot.models import RankingRequest
from preppilot.storage import Workspace
from preppilot.ui.layout import describe_error, nav_button, select_workspace, table

COLUMNS = ("name", "course", "marks", "rating", "quiz_score", "priority", "hours_override")


@dataclass
class TopicInputs:
    rows: list[dict]
    view: tuple | None = None
    seed: list[dict] | None = None
    revision: int = 0


def topic_inputs(source, ranking, previous, papers):
    ranked = {(row.course, row.topic): row for row in ranking}
    verified = {(c.name, t.name): t for c in previous.courses for t in c.topics} if previous else {}
    rows = []
    for course in source.courses:
        for topic in course.topics:
            key = (course.name, topic.name)
            saved = verified.get(key)
            row = ranked.get(key)
            rows.append(dict(
                name=topic.name, course=course.name,
                marks=topic.marks if topic.marks or course.name in papers else None,
                rating=saved.rating if saved else None, quiz_score=saved.quiz_score if saved else None,
                priority=row.priority if row else None, hours_override=saved.hours_override if saved else None,
            ))
    return TopicInputs(sorted(rows, key=lambda row: -(row["priority"] or 0)))


def verified_request(rows, exams, as_of):
    courses = []
    if any(row["course"] not in exams for row in rows):
        raise ValueError("Choose a course for every new topic.")
    for course, (day, start) in exams.items():
        selected = [row for row in rows if row["course"] == course]
        if not selected:
            raise ValueError(f"Add at least one topic for {course}.")
        if any(not row["name"] or row["rating"] is None for row in selected):
            raise ValueError(f"Enter a name and weakness rating for every topic in {course}.")
        topics = [dict(name=row["name"], marks=row["marks"] or 0, rating=int(row["rating"]),
                       quiz_score=row["quiz_score"], hours_override=row["hours_override"])
                  for row in selected]
        courses.append(dict(name=course, exam_date=day, exam_time=start, topics=topics))
    return RankingRequest(as_of=as_of, courses=courses)


def edit_rows(inputs, courses, prefix, *, quiz_only, recorded):
    with st.container(border=True, key="panel_topics_list"):
        title, filt = st.columns([3.3, 1.4], vertical_alignment="center")
        title.subheader("Topic list")
        course = filt.selectbox("Course filter", [None, *courses], format_func=lambda x: x or "All courses",
                                key=f"{prefix}:filter")
        st.caption("Weakness 1 = strongest, 5 = weakest. Leave a quiz blank when the score is unknown.")
        scope = (st.session_state.view_revision, course)
        if inputs.view != scope:
            inputs.view = scope
            inputs.revision += 1
            inputs.seed = [row.copy() for row in inputs.rows if course is None or row["course"] == course]
        frame = pd.DataFrame(inputs.seed, columns=COLUMNS).astype({
            "course": "string", "name": "string", "marks": "Float64", "rating": "Int64",
            "quiz_score": "Float64", "priority": "Float64", "hours_override": "Float64",
        })
        automatic = frame["hours_override"].isna()
        frame.loc[automatic, "hours_override"] = frame.loc[automatic, "rating"].astype("Float64")
        disabled = ["priority"]
        if course is not None:
            disabled.append("course")
        if quiz_only:
            disabled = [column for column in COLUMNS if column != "quiz_score"]
        edited = st.data_editor(
            frame, key=f"{prefix}:table:{inputs.revision}", hide_index=True,
            disabled=True if recorded else disabled,
            num_rows="fixed" if quiz_only or recorded else "delete",
            column_config={
                "course": st.column_config.SelectboxColumn("Course", options=courses, required=True),
                "name": st.column_config.TextColumn("Topic", required=True),
                "marks": st.column_config.NumberColumn("Marks", min_value=0),
                "rating": st.column_config.NumberColumn("Weakness", min_value=1, max_value=5, step=1),
                "quiz_score": st.column_config.NumberColumn("Quiz %", min_value=0, max_value=100),
                "priority": st.column_config.NumberColumn("Priority", format="%.3f"),
                "hours_override": st.column_config.NumberColumn(
                    "Study h", min_value=.01, help="Clear this cell to use the automatic estimate."),
            })
        if recorded:
            return
        originals = {(row["course"], row["name"]): row for row in inputs.seed}
        rows = edited.astype(object).where(edited.notna(), None).to_dict("records")
        for row in rows:
            if course is not None:
                row["course"] = course
            original = originals.get((row["course"], row["name"]))
            if original and original["hours_override"] is None and row["hours_override"] == original["rating"]:
                row["hours_override"] = None
        inputs.rows = ([row for row in inputs.rows if row["course"] != course] if course else []) + rows

        if not quiz_only:
            def add_topic():
                inputs.rows.append(dict.fromkeys(COLUMNS) | {"course": course or courses[0]})
                inputs.view = None

            st.button("Add topic", key=f"{prefix}:add", on_click=add_topic)


def topics_view(plans, key, work, approved, revision, draft, *, recorded=False):
    state = st.session_state
    flow = draft.flow
    extracting = bool(flow and not flow.verified and not approved)
    source = flow.transcript if extracting else (work.verified if work else None)
    if not source:
        with st.container(border=True, key="panel_topics_empty"):
            st.subheader("Topic list")
            table(("Topic", "Course", "Marks", "Weakness", "Quiz %", "Priority", "Study h"), [],
                  empty="Topics will appear after you extract exam data.")
        nav_button("Open Datesheet", "Datesheet", key="topics_datesheet", primary=True)
        return

    prefix = f"topics:{key}:{approved.id if approved else 0}:{revision}:{id(flow) if extracting else 'saved'}"
    editors = state.setdefault("topics_editors", {})
    entry = editors.get(key)
    if not entry or entry[0] != prefix:
        ranking = work.ranking if work and not extracting else ()
        entry = prefix, topic_inputs(source, ranking, work.verified if work else None,
                                    work.papers if work else ())
        editors[key] = entry
    inputs = entry[1]
    courses = [c.name for c in source.courses]
    edit_rows(inputs, courses, prefix, quiz_only=bool(approved), recorded=recorded)
    with st.expander("Why this priority?"):
        st.caption("Priority is relative marks multiplied by effective weakness and divided by days left. "
                   "The calculation uses at least one day. A quiz below 60% raises effective weakness. "
                   "Study hours default to the weakness rating.")
    if flow and flow.transcript and flow.transcript.warnings:
        with st.expander("Extraction notes"):
            for warning in flow.transcript.warnings:
                st.write(warning)
    if recorded:
        return

    ready = not draft.source_dirty and (not extracting or
                                       (draft.exams_confirmed and draft.saved_availability is not None))
    if extracting and not ready:
        if not draft.exams_confirmed or draft.source_dirty:
            nav_button("Review exam details", "Datesheet", key="topics_exams")
        if draft.saved_availability is None:
            nav_button("Set study hours", "Materials & hours", key="topics_hours")
    with st.container(border=True, key="panel_topics_save"):
        note, link, action = st.columns([3.3, 1.2, 1.3], vertical_alignment="center")
        rated = sum(row["rating"] is not None for row in inputs.rows)
        note.caption(f"{rated} of {len(inputs.rows)} topics rated. " +
                     ("Save quiz scores for the next draft." if approved else "Save to recalculate priorities."))
        with link:
            nav_button("Open Schedule", "Schedule", "inputs" if approved else "default", key="topics_schedule")
        if action.button("Save topics", key="verify", type="primary", disabled=not ready):
            try:
                if extracting:
                    request = verified_request(inputs.rows, draft.exams, draft.day)
                    candidate = replace(flow)
                    candidate.sources = flow.sources.copy()
                    candidate.steps = flow.steps.copy()
                    candidate.transcript = flow.transcript
                    candidate.confirm(request)
                    result = Workspace.from_flow(candidate)
                elif approved:
                    quizzes = {(row["course"], row["name"]): row["quiz_score"] for row in inputs.rows}
                    data = work.verified.model_dump()
                    for course in data["courses"]:
                        for topic in course["topics"]:
                            topic["quiz_score"] = quizzes[course["name"], topic["name"]]
                    request = RankingRequest.model_validate(data)
                    result = work if request == work.verified else work.model_copy(
                        update={"verified": request, "ranking": tuple(rank_topics(request))})
                else:
                    exams = {c.name: (c.exam_date, c.exam_time) for c in work.verified.courses}
                    request = verified_request(inputs.rows, exams, work.verified.as_of)
                    result = work.model_copy(update={"verified": request, "ranking": tuple(rank_topics(request))})
                if key is None:
                    new_key = plans.store.save(result)
                    state.setup_drafts.pop(None)
                    state.setup_drafts[new_key] = draft
                    select_workspace(new_key, "Topics")
                elif result != work:
                    plans.save_inputs(key, approved.id if approved else None, revision, result)
                if extracting:
                    draft.flow = candidate
                editors.pop(key, None)
                state.workspace_notice = "Topics saved for the next draft. Priorities updated."
                st.rerun()
            except ValueError as error:
                st.error(describe_error(error))
