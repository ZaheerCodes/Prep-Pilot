"""Student review of the Document Reader's proposed data."""
import pandas as pd
import streamlit as st
from pydantic import ValidationError

from preppilot.agents.reader import Transcript, read_documents
from preppilot.models import RankingRequest
from preppilot.services.documents import extract_sources
from preppilot.services.gemini import Gemini
from preppilot.setup import Setup


def review(transcript: Transcript, setup: Setup) -> RankingRequest | None:
    st.header("Check extracted data")
    for message in transcript.warnings:
        st.warning(message)
    st.write("Correct dates, times and topics. Rate each topic from 1 (strongest) to 5 (weakest).")
    st.caption("Use the last row to add topics. Delete incorrect rows. Leave unknown quiz scores blank.")
    courses = []
    for i, course in enumerate(transcript.courses):
        with st.container(border=True):
            st.subheader(course.name)
            left, right = st.columns(2)
            day = left.date_input("Exam date", value=course.exam_date, key=f"exam_{i}")
            start = right.time_input("Start time (optional)", value=course.exam_time,
                                     key=f"time_{i}", step=60)
            frame = pd.DataFrame(
                [topic.model_dump() for topic in course.topics], columns=["name", "marks"]
            ).astype({"name": "string", "marks": "Float64"})
            frame["rating"] = pd.Series(index=frame.index, dtype="Int64")
            frame["quiz_score"] = pd.Series(index=frame.index, dtype="Float64")
            edited = st.data_editor(
                frame,
                column_config={
                    "name": st.column_config.TextColumn("Topic", required=True),
                    "marks": st.column_config.NumberColumn("Paper marks", min_value=0),
                    "rating": st.column_config.NumberColumn("Weakness (1-5)", min_value=1,
                                                           max_value=5, step=1),
                    "quiz_score": st.column_config.NumberColumn("Quiz (%)", min_value=0,
                                                               max_value=100),
                },
                column_order=["name", "marks", "rating", "quiz_score"],
                num_rows="dynamic", hide_index=True, key=f"topics_{i}",
            )
            rows = edited.to_dict("records")
            for row in rows:
                if row.get("marks") is None:
                    row["marks"] = 0
            courses.append(dict(name=course.name, exam_date=day, exam_time=start, topics=rows))
    if st.button("Confirm and rank", key="verify", type="primary"):
        try:
            request = RankingRequest(as_of=setup.as_of, courses=courses)
        except ValidationError as exc:
            for error in exc.errors(include_input=False):
                field = " / ".join(map(str, error["loc"]))
                st.error(f"{field} - {error['msg']}")
            return None
        if any(c.exam_date < setup.as_of for c in request.courses):
            st.error("Correct the exam dates that are before the planning date.")
            return None
        return request
    return None


def document_reader(setup: Setup | None) -> RankingRequest | None:
    state = st.session_state
    if setup is not None:
        try:
            with st.spinner("Reading files locally..."):
                sources = extract_sources(setup)
        except ValueError as error:
            st.error(str(error))
            return None
        state.setup = setup
        state.sources = sources
        state.pop("transcript", None)
    if "sources" not in state:
        return None
    st.subheader("Document preview")
    st.caption("These are the last files you read. After changing uploads or hours, click Read my files again.")
    for source in state.sources:
        with st.expander(f"{source.course or 'Datesheet'} / {source.name}"):
            st.text(source.text)
    if "transcript" not in state:
        st.caption("Send the text shown above, file names and course tags to Gemini for extraction.")
        if st.button("Extract exam data with Gemini", type="primary"):
            with st.spinner("Finding dates, topics and marks..."):
                try:
                    state.transcript = read_documents(state.sources, Gemini(Transcript))
                except RuntimeError as error:
                    st.error(str(error))
                except Exception:
                    st.error("Extraction failed. Check your Gemini configuration and try again.")
    if "transcript" in state:
        return review(state.transcript, state.setup)
    return None
