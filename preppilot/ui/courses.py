"""Course cards, file selection, and editable extracted topic names."""
from html import escape

import pandas as pd
import streamlit as st

from preppilot.agents.priority import HOURS_PER_RATING_POINT
from preppilot.agents.reader import CourseTranscript, read_course_materials
from preppilot.services.documents import SourceText
from preppilot.services.gemini import Gemini
from preppilot.setup import FILE_TYPES
from preppilot.storage import CourseEntry, CourseTopic, TaskIds
from preppilot.ui.layout import badge, describe_error, panel_empty
from preppilot.ui.setup import CourseTopics, course_snapshot, upload_row
from preppilot.workflow.course_inputs import save_course_entries
from preppilot.workflow.exam_matching import match_exams


def updated_reading(transcript, sources, previous):
    renamed = previous.renamed if previous else {}
    names = [renamed.get(topic.name, topic.name).casefold() for topic in transcript.topics]
    return CourseTopics(
        sources=sources, extracted=transcript.topics, renamed=renamed if len(set(names)) == len(names) else {},
        warnings=transcript.warnings, revision=previous.revision + 1 if previous else 0,
    )


def accept_outline(draft, course=None):
    adding = course is None
    slot = "add_outline" if adding else f"select_outline_{course}"
    if slot not in draft.queued:
        return
    if not draft.queued[slot]:
        draft.queued.pop(slot)
        return
    with st.spinner("Reading course outline…"):
        draft.refresh_files(slot)
        item = draft.files.pop(slot)[0]
        draft.picker_versions[slot] = draft.picker_versions.get(slot, 0) + 1
        if not item.error:
            outline = SourceText(name=item.name, text=item.text, role="outline", course=None)
            papers = tuple(source for source in draft.course_sources(course) if source.role == "past_paper")
            try:
                transcript = read_course_materials(outline, papers, Gemini(CourseTranscript))
            except Exception as error:
                item.error = str(error) if isinstance(error, RuntimeError) else "Could not extract topics from this outline."
            else:
                if course is None:
                    if transcript.name is None:
                        item.error = "Could not identify a course name in the outline. Select a copy that includes its title."
                    else:
                        try:
                            course = draft.add_course(transcript.name)
                        except ValueError as error:
                            item.error = str(error)
                if not item.error:
                    draft.files[f"outline_{course}"] = [item]
                    draft.course_topics[course] = updated_reading(transcript, (outline, *papers),
                                                                  draft.course_topics.get(course))
                    draft.outline_attempts.pop(course, None)
                    if adding:
                        draft.outline_attempts.pop(None, None)
                    draft.source_dirty = True
        if item.error:
            draft.outline_attempts[course] = item


def read_outline(draft, course):
    sources = draft.course_sources(course)
    reading = draft.course_topics.get(course)
    if not sources or sources[0].role != "outline":
        if (reading and reading.sources and reading.sources[0].role == "outline"
                and not draft.files.get(f"outline_{course}")):
            draft.course_topics[course] = CourseTopics(sources=sources, revision=reading.revision + 1)
        return
    if reading and reading.sources == sources:
        return
    try:
        transcript = read_course_materials(sources[0], sources[1:], Gemini(CourseTranscript))
    except Exception as error:
        issue = str(error) if isinstance(error, RuntimeError) else "Could not extract topics from the outline."
        if reading is None:
            reading = CourseTopics()
        reading.sources = sources
        reading.issue = issue
        draft.course_topics[course] = reading
    else:
        draft.course_topics[course] = updated_reading(transcript, sources, reading)


def course_topics_table(draft, course, prefix, saved, *, locked, estimates_editable):
    reading = draft.course_topics.get(course)
    if not reading or not reading.extracted:
        st.caption("Topics will appear after an outline is read.")
        return
    topics = reading.topics
    names = [topic.name for topic in topics]
    details = draft.rated_topics(course, saved.topics if saved else ())
    estimates = [topic.hours_override or (topic.rating * HOURS_PER_RATING_POINT if topic.rating else None)
                 for topic in details]
    frame = pd.DataFrame({
        "Topic": names,
        "Weightage": pd.array([topic.marks for topic in topics], dtype="Float64"),
        "Weakness": pd.array([topic.rating for topic in details], dtype="Int64"),
        "Study hour": pd.array(estimates, dtype="Float64"),
        "Quiz": pd.array([topic.quiz_score for topic in details], dtype="Float64"),
    })
    disabled = ["Weightage"] if estimates_editable else ["Weightage", "Weakness", "Study hour"]
    edits = st.data_editor(frame, hide_index=True, key=f"{prefix}:topics:{course}:{reading.revision}",
                           disabled=True if locked else disabled,
                           column_config={
                               "Topic": st.column_config.TextColumn(required=True, width="large"),
                               "Weightage": st.column_config.NumberColumn(help="Total marks found in the past papers."),
                               "Weakness": st.column_config.NumberColumn(min_value=1, max_value=5, step=1,
                                                                        help="1 is strongest and 5 is weakest."),
                               "Study hour": st.column_config.NumberColumn(min_value=.01, format="%.2f",
                                                                           help="Clear to use the automatic estimate."),
                               "Quiz": st.column_config.NumberColumn(min_value=0, max_value=100,
                                                                    help="Enter a score from 0 to 100."),
                           })
    if locked or frame.equals(edits):
        return
    edited = [name.strip() if isinstance(name, str) else "" for name in edits["Topic"]]
    if not all(edited) or len({name.casefold() for name in edited}) != len(edited):
        st.error("Enter a distinct name for every topic.")
        return
    updated = {}
    ratings = edits["Weakness"]
    hours = edits["Study hour"]
    quizzes = edits["Quiz"]
    try:
        for index, (raw, topic) in enumerate(zip(reading.extracted, details, strict=True)):
            rating = ratings.iloc[index]
            length = hours.iloc[index]
            quiz = quizzes.iloc[index]
            length = float(length) if pd.notna(length) else None
            settings = CourseTopic(
                name=edited[index], marks=topic.marks, rating=int(rating) if pd.notna(rating) else None,
                quiz_score=float(quiz) if pd.notna(quiz) else None,
                hours_override=topic.hours_override if length == estimates[index] else length,
            )
            if settings != topic:
                updated[raw.name] = settings
    except ValueError as error:
        st.error(describe_error(error))
        return
    if not updated:
        return
    draft.topic_edits.setdefault(course, {}).update(updated)
    reading.renamed = {topic.name: name for topic, name in zip(reading.extracted, edited, strict=True)
                       if topic.name != name}
    reading.revision += 1
    draft.source_dirty = True
    st.rerun()


@st.dialog("Outline preview")
def preview_outline(item, issue, warnings):
    st.subheader(item.name, anchor=False)
    if item.error or issue or warnings:
        badge("Outline needs attention", "red")
    else:
        badge("Text ready", "green")
    with st.container(height=240, border=True, key="course_preview_text"):
        for message in (item.error, issue, *warnings):
            if message:
                st.caption(message)
        if item.text:
            st.html(f'<pre class="pp-preview">{escape(item.text)}</pre>')


def outline_picker(draft, prefix, slot, label):
    widget = f"{prefix}:{slot}:{draft.picker_versions.get(slot, 0)}"
    with st.container(key=f"outline_picker_{slot}", width="content"):
        st.file_uploader(label, type=FILE_TYPES, key=widget, label_visibility="collapsed",
                         width=128 if slot == "add_outline" else 40,
                         on_change=draft.collect, args=(slot, widget, False))


def outline_preview_action(draft, course, prefix):
    item = draft.outline_attempts.get(course) or next(iter(draft.files.get(f"outline_{course}", ())), None)
    reading = draft.course_topics.get(course)
    issue = reading.issue if reading else ""
    warnings = reading.warnings if reading else ()
    failed = item and (item.error or issue or warnings)
    status = "failed" if failed else "ready"
    with st.container(key=f"course_preview_{status}_{course}", width="content"):
        if st.button("Preview outline", icon=":material/visibility:", key=f"{prefix}:outline-preview:{course}",
                     help="Preview outline", disabled=item is None):
            preview_outline(item, issue, warnings)


def stage_courses(plans, key, work, active, revision, draft):
    previous = {course.name: course for course in work.course_entries}
    id_source = (active.proposal.workspace_inputs(plans.store.load(key))
                 if active and work.task_ids is None else work)
    registry = id_source.resolved_task_ids()
    next_course, next_topic = registry.next_course, registry.next_topic
    course_ids, topic_ids, topic_origins = {}, {}, {}
    entries, papers, exam_links = [], [], {}
    sources = [work.datesheet] if work.datesheet else []
    for index, name in draft.names.items():
        if not name:
            continue
        origin = draft.course_origins.get(index)
        old = previous.get(origin)
        if origin in work.exam_links:
            exam_links[name] = work.exam_links[origin]
        course_id = registry.courses.get(origin)
        if course_id is None:
            course_id = f"P{next_course}"
            next_course += 1
        course_ids[name] = course_id
        topic_ids[name], topic_origins[index] = {}, {}
        old_ids = registry.topics.get(origin, {})
        reading = draft.course_topics.get(index, CourseTopics())
        slots = (f"outline_{index}", f"papers_{index}")
        failed = reading.issue or any(item.error for slot in slots for item in draft.files.get(slot, ()))
        if failed:
            selected_sources = [source for source in work.sources if source.course == origin and source.role != "datesheet"]
            topics = old.topics if old else ()
            topic_ids[name].update(old_ids)
            topic_origins[index] = draft.topic_origins.get(index, {}).copy()
        else:
            selected_sources = draft.course_sources(index)
            topics = draft.rated_topics(index, old.topics if old else ()) if index in draft.course_topics else ()
            for raw, topic in zip(reading.extracted, topics, strict=True):
                topic_id = old_ids.get(draft.topic_origin(index, raw.name))
                if topic_id is None:
                    topic_id = f"T{next_topic}"
                    next_topic += 1
                topic_ids[name][topic.name] = topic_id
                topic_origins[index][raw.name] = topic.name
        sources.extend(source.model_copy(update={"course": name}) for source in selected_sources)
        if (any(source.role == "past_paper" for source in selected_sources) or
                (origin in work.papers and not any(source.role == "past_paper" and source.course == origin
                                                  for source in work.sources))):
            papers.append(name)
        day, start = work.exam_details.get(origin, (None, None))
        entries.append(CourseEntry(name=name, exam_date=day, exam_time=start, topics=tuple(topics)))

    if work.datesheet_rows:
        exam_links = match_exams(tuple(course_ids), work.datesheet_rows, exam_links).linked
        for index, course in enumerate(entries):
            exam = exam_links.get(course.name)
            if course.exam_date is None and exam and exam.exam_date and exam.exam_date >= draft.day:
                start = exam.exam_time
                entries[index] = course.model_copy(update={
                    "exam_date": exam.exam_date,
                    "exam_time": start.replace(tzinfo=None, second=0, microsecond=0) if start else None,
                })

    current = tuple(entries)
    sources = tuple(sources)
    if (current == work.course_entries and set(sources) == set(work.sources) and
            tuple(papers) == work.papers):
        draft.source_dirty = False
        draft.topic_edits.clear()
        return
    # The separate cleared-datesheet state keeps the rebuilding date boundary.
    pending_exams = ({course.name: (course.exam_date, course.exam_time) for course in entries}
                     if work.pending_exams is not None else None)
    result = save_course_entries(
        work, current, sources=sources, papers=tuple(papers), pending_exams=pending_exams, exam_links=exam_links,
        task_ids=TaskIds(
            courses=course_ids, topics=topic_ids, next_course=next_course, next_topic=next_topic,
            outline_names={draft.names[index]: {name: raw for raw, name in origins.items() if name != raw}
                           for index, origins in topic_origins.items()},
        ),
    )
    plans.save_inputs(key, active.id if active else None, revision, result)
    draft.source_dirty = False
    draft.topic_edits.clear()
    draft.course_snapshot = course_snapshot(result)
    draft.course_origins = {i: name for i, name in draft.names.items() if name}
    draft.topic_origins = topic_origins
    st.rerun()


def courses_view(plans, key, work, active, revision, draft, *, recorded=False):
    locked = recorded or bool(work and work.practice)
    prefix = f"courses:{key}:{active.id if active else 0}:{revision}"
    previous = {course.name: course for course in work.course_entries} if work else {}
    with st.container(border=True, key="panel_courses"):
        st.subheader("Course materials", anchor=False)
        if not locked:
            accept_outline(draft)
        if not draft.names:
            panel_empty("pp-courses-art", "No courses yet",
                        "Upload a course outline to see its topics here.")

        for course, name in draft.names.items():
            with st.container(border=True, key=f"course_card_{course}"):
                if not locked:
                    accept_outline(draft, course)
                    if f"papers_{course}" in draft.queued:
                        draft.refresh_files(f"papers_{course}")
                    read_outline(draft, course)
                with st.container(key=f"course_header_{course}"):
                    title, actions = st.columns([2, 1], vertical_alignment="center")
                    if not locked and draft.editing_course == course:
                        widget = f"{prefix}:name:{course}"
                        title.text_input("Course name", name, key=widget, label_visibility="collapsed",
                                         on_change=draft.rename_course, args=(course, widget))
                        if draft.name_issue:
                            title.error(draft.name_issue)
                    else:
                        title.subheader(name, anchor=False)

                    with actions, st.container(key=f"course_actions_{course}", horizontal=True,
                                               horizontal_alignment="right", vertical_alignment="center", gap="small"):
                        if not locked:
                            st.button("Edit course name", icon=":material/edit:", key=f"{prefix}:edit:{course}",
                                      help="Edit course name", disabled=draft.editing_course == course,
                                      on_click=draft.edit_course, args=(course,))
                            outline_picker(draft, prefix, f"select_outline_{course}", "Select outline")
                        outline_preview_action(draft, course, prefix)
                        if not locked:
                            st.button("Delete course", icon=":material/delete_outline:", key=f"{prefix}:remove:{course}",
                                      help="Delete course", on_click=draft.remove_course, args=(course,))

                upload_row(draft, prefix, f"papers_{course}", "Past papers", multiple=True,
                           saved=bool(work and name in work.papers), disabled=locked)
                saved = previous.get(draft.course_origins.get(course))
                reading = draft.course_topics.get(course)
                blocked = bool(reading and reading.issue) or any(
                    item.error for item in draft.files.get(f"papers_{course}", ())
                )
                course_topics_table(draft, course, prefix, saved, locked=locked or blocked,
                                    estimates_editable=not active or work.pending_courses is not None)

        if not locked:
            with st.container(key="course_add_actions", horizontal=True, horizontal_alignment="right",
                              vertical_alignment="center", gap="small"):
                if None in draft.outline_attempts:
                    outline_preview_action(draft, None, prefix)
                st.caption("Select course outline to add new course.")
                outline_picker(draft, prefix, "add_outline", "Add course")
        if work and draft.source_dirty and not locked:
            try:
                stage_courses(plans, key, work, active, revision, draft)
            except ValueError as error:
                st.error(describe_error(error))
