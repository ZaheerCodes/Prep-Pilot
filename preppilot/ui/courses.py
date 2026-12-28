"""Course materials, automatic extraction and editable topic cards."""
from copy import copy

import streamlit as st

from preppilot.agents.priority import HOURS_PER_RATING_POINT
from preppilot.agents.reader import CourseTranscript, read_course_materials
from preppilot.services.documents import SourceText
from preppilot.services.gemini import Gemini
from preppilot.setup import FILE_TYPES
from preppilot.storage import CourseEntry, CourseTopic, TaskIds
from preppilot.ui.input_board import InputBoard, file_details, input_component, queue_files
from preppilot.ui.layout import describe_error
from preppilot.ui.setup import CourseTopics, course_snapshot
from preppilot.workflow.course_inputs import save_course_entries
from preppilot.workflow.exam_matching import match_exams

_cards = input_component("courses")


def updated_reading(transcript, sources, previous):
    renamed = previous.renamed if previous else {}
    names = [renamed.get(topic.name, topic.name).casefold() for topic in transcript.topics]
    return CourseTopics(
        sources=sources, extracted=transcript.topics, renamed=renamed if len(set(names)) == len(names) else {},
        warnings=transcript.warnings, revision=previous.revision + 1 if previous else 0,
    )


def apply_outline(draft, target, item):
    if not item.text:
        draft.outline_attempts[target] = item
        return False
    outline = SourceText(name=item.name, text=item.text, role="outline", course=None)
    papers = tuple(source for source in draft.course_sources(target) if source.role == "past_paper")
    with st.spinner("Reading course outline…"):
        try:
            transcript = read_course_materials(outline, papers, Gemini(CourseTranscript))
        except Exception as error:
            item.error = str(error) if isinstance(error, RuntimeError) else "Could not extract topics from this outline."
            draft.outline_attempts[target] = item
            return False

    course = target
    if course is None:
        try:
            if transcript.name is None:
                raise ValueError("Could not identify a course name in the outline. Select a copy that includes its title.")
            course = draft.add_course(transcript.name)
        except ValueError as error:
            item.error = str(error)
            draft.outline_attempts[target] = item
            return False

    item.error = ""
    draft.files[f"outline_{course}"] = [item]
    draft.course_topics[course] = updated_reading(transcript, (outline, *papers), draft.course_topics.get(course))
    draft.outline_attempts.pop(target, None)
    draft.source_dirty = True
    return True


def accept_outline(draft, course=None):
    slot = "add_outline" if course is None else f"select_outline_{course}"
    if not draft.queued.get(slot):
        draft.queued.pop(slot, None)
        return None
    with st.spinner("Reading the outline file…"):
        draft.refresh_files(slot)
    item = draft.files.pop(slot)[0]
    draft.picker_versions[slot] = draft.picker_versions.get(slot, 0) + 1
    return None if apply_outline(draft, course, item) else item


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


def edit_topic(draft, course, saved, event, estimates_editable):
    reading = draft.course_topics[course]
    topics = draft.rated_topics(course, saved.topics if saved else ())
    index = event["index"]
    if not 0 <= index < len(topics) or reading.revision != event["revision"]:
        raise ValueError("The outline changed. Try the edit again.")
    topic = topics[index]
    field, value = event["field"], event["value"]
    fields = topic.model_dump()
    if field == "name":
        value = value.strip()
        if not value or any(i != index and t.name.casefold() == value.casefold() for i, t in enumerate(topics)):
            raise ValueError("Enter a distinct name for every topic.")
    elif field != "quiz_score" and (not estimates_editable or field not in ("rating", "hours_override")):
        raise ValueError("This estimate is locked.")
    elif field == "hours_override" and value is not None and value < .01:
        raise ValueError("Enter at least 0.01 hours or clear the field for an automatic estimate.")
    fields[field] = value
    updated = CourseTopic.model_validate(fields)
    if updated == topic:
        return
    raw = reading.extracted[index].name
    if updated.name != raw:
        reading.renamed[raw] = updated.name
    else:
        reading.renamed.pop(raw, None)
    draft.topic_edits.setdefault(course, {})[raw] = updated
    reading.revision += 1
    draft.source_dirty = True


def blocked(draft, course):
    reading = draft.course_topics.get(course)
    return bool(reading and reading.issue) or any(item.error for item in draft.files.get(f"papers_{course}", ()))


def course_action(board, draft, work, previous, estimates_editable, plans, key):
    event = board.event
    action = event.get("action")
    undo_key = board.key + ":undo"
    if not action:
        return
    undo = st.session_state.pop(undo_key, None)
    if action == "undo":
        if not undo or undo[0] != board.version:
            raise ValueError("The courses changed. That removal can no longer be undone.")
        _, original, saved = undo
        if work:
            plans.save_inputs(key, *board.version, saved)
        st.session_state.setup_drafts[key] = original
        st.rerun()
    course = event.get("course")
    if course is not None and course not in draft.names:
        raise ValueError("This course has changed. Select it again.")
    if action == "outline":
        slot = "add_outline" if course is None else f"select_outline_{course}"
        queue_files(draft, slot, event["files"], FILE_TYPES)
        accept_outline(draft, course)
    elif action == "approve":
        item = draft.outline_attempts.get(course)
        if item and item.text:
            apply_outline(draft, course, item)
    elif action == "reject":
        draft.outline_attempts.pop(course, None)
    elif course is None:
        return
    elif action == "rename":
        draft.rename_course(course, event["value"])
        if draft.name_issue:
            raise ValueError(draft.name_issue)
    elif action == "remove":
        # The next edit invalidates Undo. Keep file contents shared, not copied.
        original = copy(draft)
        for attr, value in vars(draft).items():
            if isinstance(value, dict):
                setattr(original, attr, value.copy())
        version, revision = board.version
        st.session_state[undo_key] = ((version, revision + int(work is not None)), original, work)
        st.session_state.workspace_notice = f"{draft.names[course]} removed."
        draft.remove_course(course)
    elif action == "topic" and not blocked(draft, course):
        saved = previous.get(draft.course_origins.get(course))
        edit_topic(draft, course, saved, event, estimates_editable)
    elif action in ("papers", "clearPapers"):
        slot = f"papers_{course}"
        if action == "papers":
            queue_files(draft, slot, event["files"], FILE_TYPES, multiple=True)
            draft.refresh_files(slot)
            draft.source_dirty = True
        else:
            index = event.get("index")
            if index is not None and not 0 <= index < len(draft.files.get(slot, ())):
                raise ValueError("These papers have changed.")
            draft.clear(slot, index)
        read_outline(draft, course)
        if blocked(draft, course):
            st.session_state[board.key + ":papers"] = course


def courses_view(plans, key, work, active, revision, draft, *, recorded=False, baseline=None):
    board = InputBoard("courses", plans, key, work, active, revision, baseline, recorded)
    previous = {course.name: course for course in work.course_entries} if work else {}
    estimates_editable = not active or work.pending_courses is not None
    try:
        course_action(board, draft, work, previous, estimates_editable, plans, key)
        if work and draft.source_dirty and not board.locked:
            stage_courses(plans, key, work, active, revision, draft)
    except ValueError as error:
        board.error(describe_error(error))

    def exam_order(index):
        name = draft.names[index]
        day, start = (work.exam_details if work else draft.exams).get(name, (None, None))
        return day is None, day, start is None, start, name

    palette = {i: n % 3 for n, i in enumerate(sorted(draft.names, key=exam_order))}
    courses = []
    for i, name in sorted(draft.names.items(), key=lambda item: item[1].casefold()):
        reading = draft.course_topics.get(i, CourseTopics())
        saved = previous.get(draft.course_origins.get(i))
        topics = draft.rated_topics(i, saved.topics if saved else ()) if i in draft.course_topics else ()
        outline = draft.outline_attempts.get(i) or next(iter(draft.files.get(f"outline_{i}", ())), None)
        courses.append({
            "id": i, "name": name, "palette": palette[i], "exam": exam_order(i)[1] is not None, "revision": reading.revision,
            "topics": [topic.model_dump() for topic in topics], "blocked": blocked(draft, i),
            "outline": file_details(outline), "issue": reading.issue, "warnings": list(reading.warnings),
            "papers": [file_details(item) for item in draft.files.get(f"papers_{i}", ())],
            "savedPapers": bool(work and name in work.papers),
        })
    undo = st.session_state.get(board.key + ":undo")
    board.render(_cards, courses=courses, estimatesEditable=estimates_editable,
                 hoursPerPoint=HOURS_PER_RATING_POINT, extensions=list(FILE_TYPES),
                 undo=bool(undo and undo[0] == board.version and st.session_state.get("workspace_notice")),
                 attempt=file_details(draft.outline_attempts.get(None)),
                 showPapers=st.session_state.pop(board.key + ":papers", None))
