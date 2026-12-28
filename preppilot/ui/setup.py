"""Checked uploads and the working setup state."""
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from html import escape
from time import perf_counter

import streamlit as st
from pydantic import ValidationError

from preppilot.agents.reader import ExtractedCourse, ExtractedExam, ExtractedTopic, Transcript
from preppilot.models import RankingRequest
from preppilot.services.documents import SourceText, read_text
from preppilot.setup import FILE_TYPES, Document
from preppilot.storage import CourseTopic, Workspace
from preppilot.ui.layout import badge, describe_error, select_workspace
from preppilot.workflow.coordinator import Coordinator, PreparedSetup, Step
from preppilot.workflow.exam_matching import match_exams


@dataclass
class CheckedFile:
    file: Document | None
    name: str
    text: str = ""
    error: str = ""
    elapsed_ms: int = 0


@dataclass
class CourseTopics:
    sources: tuple[SourceText, ...] = ()
    extracted: tuple[ExtractedTopic, ...] = ()
    renamed: dict[str, str] = field(default_factory=dict)
    issue: str = ""
    warnings: tuple[str, ...] = ()
    revision: int = 0

    @property
    def topics(self):
        return tuple(topic.model_copy(update={"name": self.renamed[topic.name]})
                     if topic.name in self.renamed else topic for topic in self.extracted)


@dataclass
class SetupDraft:
    day: date = field(default_factory=lambda: date.today())
    names: dict[int, str] = field(default_factory=dict)
    files: dict[str, list[CheckedFile]] = field(default_factory=dict)
    queued: dict[str, list[tuple[str, bytes]]] = field(default_factory=dict)
    picker_versions: dict[str, int] = field(default_factory=dict)
    next_course: int = 0
    editing_course: int | None = None
    name_issue: str = ""
    course_topics: dict[int, CourseTopics] = field(default_factory=dict)
    outline_attempts: dict[int | None, CheckedFile] = field(default_factory=dict)
    course_snapshot: tuple | None = None
    course_origins: dict[int, str] = field(default_factory=dict)
    topic_origins: dict[int, dict[str, str]] = field(default_factory=dict)
    topic_edits: dict[int, dict[str, CourseTopic]] = field(default_factory=dict)
    flow: Coordinator | None = None
    saved_availability: tuple[float, dict[date, float]] | None = None
    exams: dict = field(default_factory=dict)
    exams_confirmed: bool = False
    exams_revision: int = 0
    source_dirty: bool = False
    synced_datesheet: SourceText | None = None
    synced_exam_links: dict[str, ExtractedExam] = field(default_factory=dict)
    synced_exam_rows: tuple[ExtractedExam, ...] = ()
    datesheet_issue: str = ""
    datesheet_needs_review: bool = False
    extraction_sources: tuple | None = None
    exam_rows: tuple[ExtractedExam, ...] = ()
    confirmed_matches: dict[str, ExtractedExam] = field(default_factory=dict)
    manual_exams: dict[str, tuple] = field(default_factory=dict)
    datesheet_warnings: tuple[str, ...] = ()

    def add_course(self, name):
        if any(existing.casefold() == name.casefold() for existing in self.names.values()):
            raise ValueError("A course with this name already exists. Select a new outline on that course to replace it.")
        course = self.next_course
        self.source_dirty = True
        self.names[course] = name
        self.next_course += 1
        return course

    def edit_course(self, course):
        self.editing_course = course
        self.name_issue = ""

    def rename_course(self, course, widget):
        name = st.session_state[widget].strip()
        if not name:
            self.name_issue = "Enter a course name."
            return
        if any(i != course and existing.casefold() == name.casefold() for i, existing in self.names.items()):
            self.name_issue = "Choose a different name for this course."
            return
        if name != self.names[course]:
            self.source_dirty = True
            old_name = self.names[course]
            if old_name in self.confirmed_matches:
                self.confirmed_matches[name] = self.confirmed_matches.pop(old_name)
            if old_name in self.manual_exams:
                self.manual_exams[name] = self.manual_exams.pop(old_name)
            self.names[course] = name
        self.edit_course(None)

    def course_sources(self, course):
        return tuple(SourceText(name=item.name, role=role, course=None, text=item.text)
                     for role, slot in (("outline", f"outline_{course}"), ("past_paper", f"papers_{course}"))
                     for item in self.files.get(slot, ()) if item.text and not item.error)

    def topic_origin(self, course, raw_name):
        aliases = self.topic_origins.get(course, {})
        if raw_name in aliases:
            return aliases[raw_name]
        return raw_name if raw_name not in aliases.values() else None

    def rated_topics(self, course, saved=()):
        reading = self.course_topics[course]
        previous = {topic.name: topic for topic in saved}
        edits = self.topic_edits.get(course, {})
        topics = []
        for raw, extracted in zip(reading.extracted, reading.topics, strict=True):
            details = edits.get(raw.name) or previous.get(self.topic_origin(course, raw.name))
            fields = {"name": extracted.name, "marks": extracted.marks or 0}
            topics.append(details.model_copy(update=fields) if details else CourseTopic(**fields))
        return tuple(topics)

    def matched_exams(self, names, earliest):
        matched = match_exams(names, self.exam_rows, self.confirmed_matches).linked
        exams = {}
        for name, exam in matched.items():
            when = exam.exam_date
            start = exam.exam_time
            exams[name] = (when if when and when >= earliest else None,
                           start.replace(tzinfo=None, second=0, microsecond=0) if start else None)
        exams.update({name: value for name, value in self.manual_exams.items() if name in names})
        return exams

    def remove_course(self, course):
        self.source_dirty = True
        name = self.names.pop(course)
        self.confirmed_matches.pop(name, None)
        self.manual_exams.pop(name, None)
        self.course_topics.pop(course, None)
        self.topic_edits.pop(course, None)
        self.outline_attempts.pop(course, None)
        if self.editing_course == course:
            self.edit_course(None)
        for slot in (f"outline_{course}", f"papers_{course}"):
            self.files.pop(slot, None)
            self.queued.pop(slot, None)

    def collect(self, slot, widget, mark_dirty=True):
        if mark_dirty and slot != "datesheet":
            self.source_dirty = True
        value = st.session_state[widget]
        uploads = value if isinstance(value, list) else ([value] if value else [])
        self.queued[slot] = [(f.name, f.getvalue()) for f in uploads]

    def clear(self, slot, index=None):
        self.source_dirty = True
        if index is None:
            self.files.pop(slot, None)
        else:
            self.files[slot].pop(index)
        self.queued.pop(slot, None)
        self.picker_versions[slot] = self.picker_versions.get(slot, 0) + 1

    def refresh_files(self, slot):
        queued = self.queued.pop(slot)
        previous = {(item.name, sha256(item.file.content).digest()): item
                    for item in self.files.get(slot, []) if item.file}
        checked = []
        for name, content in queued:
            old = previous.get((name, sha256(content).digest()))
            if old:
                checked.append(old)
                continue
            started = perf_counter()
            file = None
            try:
                file = Document(name=name, content=content)
                result = CheckedFile(file, name, text=read_text(file))
            except (ValidationError, ValueError):
                result = CheckedFile(file, name, error="Choose an unlocked file or a clearer scan.")
            result.elapsed_ms = round((perf_counter() - started) * 1000)
            checked.append(result)
        self.files[slot] = checked

    def build(self):
        """Assemble reader input from locally checked source text."""
        issues = []

        def sources(slot, title, role, course=None):
            files = self.files.get(slot, [])
            if not files and role != "past_paper":
                issues.append(f"Upload {title}.")
            for item in files:
                if item.error:
                    issues.append(f"Replace or remove unreadable {item.name}.")
            return [SourceText(name=item.name, role=role, course=course, text=item.text)
                    for item in files if not item.error]

        datesheet = sources("datesheet", "the exam datesheet", "datesheet")
        courses = []
        for i, name in self.names.items():
            if not name:
                issues.append("Enter a name for each course.")
            label = name or "this course"
            outline = sources(f"outline_{i}", f"the outline for {label}", "outline", name)
            papers = sources(f"papers_{i}", "past papers", "past_paper", name)
            courses.append(dict(name=name, outline=next(iter(outline), None), past_papers=papers))
        if issues:
            return None, issues
        hours, days = self.saved_availability or (0.0, {})
        try:
            return PreparedSetup(as_of=self.day, datesheet=datesheet[0], usual_hours=hours,
                                 overrides=days, courses=courses), []
        except ValidationError as error:
            return None, [describe_error(error)]


def course_snapshot(work):
    return (tuple((course.name, tuple((topic.name, topic.marks) for topic in course.topics))
                  for course in work.course_entries),
            tuple(source for source in work.sources if source.role != "datesheet"))


def current_draft(work=None):
    state = st.session_state
    key = state.workspace
    drafts = state.setdefault("setup_drafts", {})
    draft = drafts.setdefault(key, SetupDraft())
    if work and (snapshot := course_snapshot(work)) != draft.course_snapshot:
        draft.names.clear()
        draft.course_topics.clear()
        draft.outline_attempts.clear()
        draft.course_origins.clear()
        draft.topic_origins.clear()
        draft.topic_edits.clear()
        draft.edit_course(None)
        draft.source_dirty = False
        draft.files = {slot: files for slot, files in draft.files.items() if slot == "datesheet"}
        draft.queued = {slot: files for slot, files in draft.queued.items() if slot == "datesheet"}
        for course in work.course_entries:
            i = draft.next_course
            draft.next_course += 1
            draft.names[i] = draft.course_origins[i] = course.name
            for source in snapshot[1]:
                if source.course == course.name:
                    group = "outline" if source.role == "outline" else "papers"
                    draft.files.setdefault(f"{group}_{i}", []).append(CheckedFile(None, source.name, text=source.text))
            originals = (work.task_ids.outline_names.get(course.name, {}) if work.task_ids else {})
            restored = {originals.get(topic.name, topic.name): topic.name for topic in course.topics}
            draft.course_topics[i] = CourseTopics(
                sources=draft.course_sources(i),
                extracted=tuple(
                    ExtractedTopic(name=originals.get(topic.name, topic.name),
                                   marks=topic.marks if topic.marks or course.name in work.papers else None)
                    for topic in course.topics
                ),
                renamed={raw: name for raw, name in restored.items() if raw != name},
            )
            draft.topic_origins[i] = restored
        draft.course_snapshot = snapshot
    if work:
        draft.day = work.verified.as_of
    if work and work.datesheet != draft.synced_datesheet:
        source = work.datesheet
        selected = next(iter(draft.files.get("datesheet", ())), None)
        if not source or not selected or (selected.name, selected.text) != (source.name, source.text):
            draft.datesheet_issue = ""
            draft.datesheet_needs_review = False
            draft.exam_rows = ()
            draft.confirmed_matches.clear()
            draft.manual_exams.clear()
            draft.datesheet_warnings = ()
            if source:
                draft.files["datesheet"] = [CheckedFile(None, source.name, text=source.text)]
            else:
                draft.files.pop("datesheet", None)
        draft.exam_rows = work.datesheet_rows
        draft.confirmed_matches = work.exam_links.copy()
        draft.synced_datesheet = source
        draft.synced_exam_links = work.exam_links
        draft.synced_exam_rows = work.datesheet_rows
    elif work and (work.exam_links != draft.synced_exam_links or work.datesheet_rows != draft.synced_exam_rows):
        selected = next(iter(draft.files.get("datesheet", ())), None)
        source = work.datesheet
        if source and selected and (selected.name, selected.text) == (source.name, source.text):
            draft.exam_rows = work.datesheet_rows
            draft.confirmed_matches = work.exam_links.copy()
            draft.manual_exams.clear()
        draft.synced_exam_links = work.exam_links
        draft.synced_exam_rows = work.datesheet_rows
    if work:
        draft.saved_availability = work.usual_hours, dict(work.overrides)
    return draft


@st.dialog("Preview text", width="large")
def preview_file(name, body):
    st.subheader(name)
    st.caption("Extracted text from the uploaded file")
    with st.container(height=430):
        st.html(f'<pre class="pp-preview">{escape(body)}</pre>')
    if st.button("Close preview", type="primary"):
        st.rerun()


def upload_row(draft, prefix, slot, label, *, multiple=False, saved=False, disabled=False):
    if slot in draft.queued:
        message = st.empty()
        message.info(f"Reading {label.lower()} locally...")
        draft.refresh_files(slot)
        message.empty()
    checked = draft.files.get(slot, [])
    with st.container(key=f"file_row_{slot}"):
        name, status, preview, picker = st.columns([2.4, 1.05, 1.15, .85], vertical_alignment="center")
        single = checked[0] if len(checked) == 1 else None
        filename = single.name if single else (f"{len(checked)} files" if checked else "")
        hint = filename or ("Confirmed in saved workspace" if saved else
                            ("No papers selected" if multiple else "No file selected"))
        name.html(f'<div class="pp-file">{escape(label)}<small>{escape(hint)}</small></div>')
        with status:
            if single and single.error:
                badge("Unreadable", "red")
            elif single:
                badge("Text ready", "green")
            elif not checked:
                badge("Saved" if saved else ("Optional" if multiple else "Required"))
        with preview:
            if single and single.text and st.button(
                "Preview text", key=f"{prefix}:preview:{slot}", help=f"Preview {single.name}"
            ):
                preview_file(single.name, single.text)
        with picker:
            with st.popover("Replace" if checked else "Upload", disabled=disabled):
                widget = f"{prefix}:{slot}:{draft.picker_versions.get(slot, 0)}"
                st.file_uploader(label, type=FILE_TYPES, accept_multiple_files=multiple, key=widget,
                                 on_change=draft.collect, args=(slot, widget))
                if checked:
                    st.button("Remove files" if multiple else "Remove file", key=f"{prefix}:clear:{slot}",
                              on_click=draft.clear, args=(slot,))
        if single and single.error:
            st.caption(single.error)
        if len(checked) > 1:
            for index, item in enumerate(checked):
                file, file_status, action = st.columns([2.4, 1.05, 2], vertical_alignment="center")
                file.text(item.name)
                with file_status:
                    badge("Unreadable" if item.error else "Text ready", "red" if item.error else "green")
                if item.text and action.button("Preview text", key=f"{prefix}:preview:{slot}:{index}",
                                               help=f"Preview {item.name}"):
                    preview_file(item.name, item.text)
                if item.error and not disabled:
                    action.button("Remove unreadable file", key=f"{prefix}:remove:{slot}:{index}",
                                  on_click=draft.clear, args=(slot, index))


def extract_setup(draft):
    setup, _ = draft.build()
    if not setup:
        return
    readings = [(name, draft.course_topics.get(i), draft.course_sources(i)) for i, name in draft.names.items()]
    if not all(reading and reading.extracted and not reading.issue and reading.sources == sources
               for _, reading, sources in readings):
        return
    if draft.datesheet_needs_review or (not draft.exam_rows and draft.datesheet_issue):
        return
    names = tuple(draft.names.values())
    exams = dict.fromkeys(names, (None, None))
    exams.update(draft.matched_exams(names, setup.as_of))
    courses = tuple(ExtractedCourse(name=name, exam_date=exams[name][0], exam_time=exams[name][1],
                                    topics=reading.topics) for name, reading, _ in readings)
    warnings = (*draft.datesheet_warnings, *(warning for _, reading, _ in readings for warning in reading.warnings))
    signature = (setup, courses, warnings)
    if draft.extraction_sources == signature and draft.flow:
        draft.source_dirty = False
        return
    draft.extraction_sources = signature
    flow = Coordinator(setup)
    flow.prepare()
    flow.steps.append(Step(agent="Document processing", attempt=1, model=None, tokens=None,
                           elapsed_ms=sum(f.elapsed_ms for group in draft.files.values() for f in group),
                           error=None))
    flow.transcript = Transcript(courses=courses, warnings=warnings)
    draft.flow = flow
    draft.exams = exams
    draft.exams_confirmed = all(day is not None for day, _ in exams.values())
    draft.exams_revision += 1
    draft.source_dirty = False


def complete_setup(store, draft):
    """Save the initial workspace once availability, exams and ratings are present."""
    flow = draft.flow
    if not flow or draft.source_dirty or not draft.exams_confirmed or draft.saved_availability is None:
        return
    courses = []
    for index, name in draft.names.items():
        topics = draft.rated_topics(index)
        if not topics or any(topic.rating is None for topic in topics):
            return
        day, start = draft.exams[name]
        courses.append({"name": name, "exam_date": day, "exam_time": start,
                        "topics": [topic.model_dump() for topic in topics]})
    try:
        flow.confirm(RankingRequest(as_of=draft.day, courses=courses))
        links = match_exams(tuple(draft.exams), draft.exam_rows, draft.confirmed_matches).linked
        work = Workspace.from_flow(flow).model_copy(update={"datesheet_rows": draft.exam_rows, "exam_links": links})
        key = store.save(work)
    except ValueError as error:
        st.error(describe_error(error))
        return
    st.session_state.setup_drafts.pop(None, None)
    st.session_state.setup_drafts[key] = draft
    select_workspace(key)
    st.rerun()
