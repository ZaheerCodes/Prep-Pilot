"""Preview the two working views with the bundled example."""
from datetime import date
from html import escape

import streamlit as st

from preppilot.agents.priority import rank_topics
from preppilot.models import RankingRequest


def header(day: date) -> None:
    st.html(f"""
    <div class="mast">
      <strong><svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
        <rect width="36" height="36" rx="11" fill="#2854cb"/>
        <path fill="white" d="M6 16 30 6 20 30 16 20 26 10 14 19Z"/>
      </svg>PrepPilot</strong>
      <span>Sample data &nbsp; &middot; &nbsp; {day:%d %b %Y}</span>
    </div>""")


def check_data(request: RankingRequest) -> None:
    st.title("Check data")
    st.write("Rate your weakness from 1 (strongest) to 5 (weakest). Leave unknown quiz scores blank.")
    with st.form("ratings"):
        courses = []
        for i, course in enumerate(request.courses):
            st.subheader(f"{course.name} &middot; {course.exam_date:%d %b}")
            topics = []
            for j, topic in enumerate(course.topics):
                name, rating, quiz = st.columns([2, 2, 1], vertical_alignment="center")
                name.write(topic.name)
                weakness = rating.select_slider(
                    "Weakness", options=[1, 2, 3, 4, 5], value=topic.rating, key=f"rating_{i}_{j}"
                )
                score = quiz.number_input(
                    "Latest quiz (%)", 0.0, 100.0, value=topic.quiz_score, key=f"quiz_{i}_{j}"
                )
                topics.append(dict(topic.model_dump(), rating=weakness, quiz_score=score))
            courses.append(dict(course.model_dump(), topics=topics))
        if st.form_submit_button("Confirm and rank", type="primary"):
            st.session_state.request = RankingRequest(as_of=request.as_of, courses=courses)
            st.session_state.show_results = True
            st.rerun()


def priorities(request: RankingRequest) -> None:
    ranked = rank_topics(request)
    st.title("Topic priorities")
    st.write("Use Check data to adjust your ratings and see how the order changes.")
    top = ranked[0]
    st.html(f"""
    <section class="focus">
      <div><small>FIRST TO STUDY</small><h2>{escape(top.topic)}</h2>
      {escape(top.course)} &nbsp; &middot; &nbsp; {top.days_left} days until exam</div>
      <div><small>PRIORITY SCORE</small><b>{top.priority:.4f}</b>
      {top.weightage:.0%} &times; {top.weakness:g} &divide; {max(1, top.days_left)}</div>
    </section>""")

    rows = []
    for position, item in enumerate(ranked, 1):
        rows.append(f"""
        <tr><td>{position:02}</td>
        <td><strong>{escape(item.topic)}</strong><br><span>{escape(item.course)}</span></td>
        <td>{item.weightage:.1%}</td><td>{item.weakness:g}</td><td>{item.days_left}</td>
        <td><b>{item.priority:.4f}</b>
        <progress value="{item.priority}" max="{top.priority}"></progress></td>
        <td>{item.hours:g} h</td></tr>""")
    st.html(f"""
    <div class="ranking"><table>
      <thead><tr><th>#</th><th>Topic</th><th>Weight</th><th>Weakness</th>
      <th>Days left</th><th>Priority</th><th>Estimate</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table></div>""")
    with st.expander("How are priorities calculated?"):
        st.write("Priority = topic weight x weakness / days left (minimum one day). "
                 "A quiz below 60% currently increases weakness by 20%.")
        for item in ranked:
            st.write(f"**{item.topic}** &mdash; {item.reason}")
