"""Read-only view of the priority calculations."""
import pandas as pd
import streamlit as st

from preppilot.agents.priority import HOURS_PER_RATING_POINT


def topics_priority_view(work, draft):
    courses = work.course_entries if work else ()
    ranking = {(row.course, row.topic): row for row in work.ranking} if work and work.pending_courses is None else {}
    catalog = [(course.name, course.topics) for course in courses] if work else [
        (name, draft.rated_topics(index)) for index, name in draft.names.items() if index in draft.course_topics
    ]
    with st.container(border=True, key="panel_topics_list"):
        title, filters = st.columns([3.3, 1.4], vertical_alignment="center")
        title.subheader("Topic priorities", anchor=False)
        selected = filters.selectbox("Course filter", [None, *(name for name, _ in catalog)],
                                     format_func=lambda name: name or "All courses")
        rows = []
        for name, topics in catalog:
            if selected is not None and name != selected:
                continue
            for topic in topics:
                ranked = ranking.get((name, topic.name))
                hours = topic.hours_override or (topic.rating * HOURS_PER_RATING_POINT if topic.rating else None)
                rows.append((topic.name, name, topic.marks if topic.marks or (work and name in work.papers) else None,
                             topic.rating, topic.quiz_score, ranked.priority if ranked else None, hours))
        if rows:
            columns = ["Topic", "Course", "Weightage", "Weakness", "Quiz", "Priority", "Study hour"]
            frame = pd.DataFrame(rows, columns=columns).sort_values("Priority", ascending=False, kind="stable")
            st.dataframe(frame, hide_index=True, column_config={
                "Priority": st.column_config.NumberColumn(format="%.3f"),
                "Study hour": st.column_config.NumberColumn(format="%.2f"),
            })
        else:
            st.caption("Topic priorities appear after you add course outlines and complete setup.")
        with st.expander("Why this priority?"):
            st.caption("Priority is relative marks multiplied by effective weakness and divided by days left. "
                       "The calculation uses at least one day. A quiz below 60% raises effective weakness.")
        if draft.flow and draft.flow.transcript and draft.flow.transcript.warnings:
            with st.expander("Extraction notes"):
                for warning in draft.flow.transcript.warnings:
                    st.write(warning)
