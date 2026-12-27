"""Collect changes separately from the active schedule until approval."""
from datetime import date

import streamlit as st

from preppilot.agents.progress import description
from preppilot.agents.scheduler import topics, exams



def changes(plans, approved, work, pending):
    marks = plans.progress(approved.id)
    previous = pending.proposal.change if pending else None
    seed = previous.work if previous else work
    start = max(date.today(), work.verified.as_of)
    missed = [s for s, status in marks.items() if status == "Not studied"]
    for block in missed:
        st.warning(f"Missed {description(work, block)} on {block.day}.")
    prefix = f"update_{approved.id}_{pending.id if pending else 0}"
    with st.expander("Re-plan remaining work", expanded=bool(missed)):
        st.caption("Completed sessions stay in place. Changes take effect only after approval.")
        hours = st.number_input("New usual hours", 0.0, 24.0, seed.usual_hours, step=.5,
                                key=prefix + "usual")
        overrides = dict(seed.overrides)
        for day in sorted(overrides):
            if day >= start:
                overrides[day] = st.number_input(f"Hours on {day}", 0.0, 24.0,
                                                overrides[day], step=.5, key=prefix + str(day))
        day = st.date_input("Change another day", value=None, min_value=start, key=prefix + "date")
        if day:
            overrides[day] = st.number_input("Hours for that day", 0.0, 24.0,
                                            seed.hours_on(day), step=.5, key=prefix + "override")
        dates = {}
        quizzes = {}
        st.subheader("Check exam dates and quiz scores")
        for i, course in enumerate(seed.verified.courses):
            dates[course.name] = st.date_input(course.name, course.exam_date, key=f"{prefix}_exam{i}")
            for j, topic in enumerate(course.topics):
                quizzes[course.name, topic.name] = st.number_input(
                    f"{topic.name} / Latest quiz (%)", 0.0, 100.0, topic.quiz_score,
                    key=f"{prefix}_quiz{i}_{j}")
        return dict(hours=hours, overrides=overrides, dates=dates, quizzes=quizzes)


def comparison(current, proposed, work):
    st.subheader("Review proposed changes")
    for trigger in proposed.proposal.change.triggers:
        st.info(trigger)
    draft = proposed.proposal.final.draft
    if not draft:
        return
    old = current.proposal.final.draft
    days = sorted({s.day for s in (*old.sessions, *draft.sessions)})
    def entries(plan, day):
        return ", ".join(f"{description(work, s)} {s.hours:g}h"
                         for s in plan.sessions if s.day == day and
                         (s.task in topics(work) or s.task in exams(work)))
    for day in days:
        left, right = entries(old, day), entries(draft, day)
        if left != right:
            with st.container(border=True):
                st.write(f"**{day:%a, %d %b}**")
                before, after = st.columns(2)
                before.caption("Current")
                after.caption("Proposed")
                before.text(left or "Free day")
                after.text(right or "Free day")
