"""Per-file local checks and workspace availability."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from hashlib import sha256
from html import escape
from time import perf_counter

import streamlit as st
from pydantic import ValidationError

from preppilot.agents.reader import Transcript
from preppilot.services.documents import SourceText, read_text
from preppilot.services.gemini import Gemini
from preppilot.setup import FILE_TYPES, Document
from preppilot.ui.layout import badge, describe_error, nav_button
from preppilot.workflow.coordinator import Coordinator, PreparedSetup, Step


@dataclass
class CheckedFile:
    file: Document | None
    name: str
    text: str = ""
    error: str = ""
    elapsed_ms: int = 0


@dataclass
class SetupDraft:
    day: date = field(default_factory=lambda: date.today())
    names: dict[int, str] = field(default_factory=lambda: {0: ""})
    hours: float | None = None
    overrides: dict[int, tuple[date, float]] = field(default_factory=dict)
    files: dict[str, list[CheckedFile]] = field(default_factory=dict)
    queued: dict[str, list[tuple[str, bytes]]] = field(default_factory=dict)
    picker_versions: dict[str, int] = field(default_factory=dict)
    next_course: int = 1
    next_day: int = 0
    flow: Coordinator | None = None
    saved_availability: tuple[float, dict[date, float]] | None = None
    exams: dict = field(default_factory=dict)
    exams_confirmed: bool = False
    source_dirty: bool = False

    def add_course(self):
        self.source_dirty = True
        self.names[self.next_course] = ""
        self.next_course += 1

    def rename_course(self, course, widget):
        self.source_dirty = True
        self.names[course] = st.session_state[widget].strip()

    def add_day(self, start):
        used = {day for day, _ in self.overrides.values()}
        day = next(start + timedelta(days=i) for i in range(1, len(used) + 2)
                   if start + timedelta(days=i) not in used)
        self.overrides[self.next_day] = (day, 0.0)
        self.next_day += 1

    def remove_course(self, course):
        self.source_dirty = True
        self.names.pop(course)
        for slot in (f"outline_{course}", f"papers_{course}"):
            self.files.pop(slot, None)
            self.queued.pop(slot, None)

    def collect(self, slot, widget):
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


def current_draft(work=None):
    state = st.session_state
    key = state.workspace
    drafts = state.setdefault("setup_drafts", {})
    if key not in drafts:
        draft = SetupDraft()
        if work:
            draft.day = work.verified.as_of
            draft.names = {i: c.name for i, c in enumerate(work.verified.courses)}
            draft.next_course = len(draft.names)
            name_slots = {name: i for i, name in draft.names.items()}
            for source in work.sources:
                if source.role == "datesheet":
                    slot = "datesheet"
                elif source.course in name_slots:
                    group = "outline" if source.role == "outline" else "papers"
                    slot = f"{group}_{name_slots[source.course]}"
                else:
                    continue
                draft.files.setdefault(slot, []).append(CheckedFile(None, source.name, text=source.text))
        drafts[key] = draft
    draft = drafts[key]
    if work and draft.saved_availability != (work.usual_hours, work.overrides):
        draft.hours = work.usual_hours
        draft.overrides = dict(enumerate(sorted(work.overrides.items())))
        draft.next_day = len(draft.overrides)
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


def availability(draft, prefix, start, locked):
    draft.hours = st.number_input("Usual hours per day", 0.0, 24.0, draft.hours,
                                 key=f"{prefix}:hours", step=.5, disabled=locked)
    st.caption("Override a specific date or enter 0 for a day off.")
    for i, (day, hours) in list(draft.overrides.items()):
        if day < start:
            continue
        when, length, remove = st.columns([1.4, 1, .5], vertical_alignment="bottom")
        day = when.date_input("Study date", day, key=f"{prefix}:day:{i}", min_value=start, disabled=locked)
        hours = length.number_input("Hours", 0.0, 24.0, hours, step=.5,
                                    key=f"{prefix}:amount:{i}", disabled=locked)
        draft.overrides[i] = day, hours
        remove.button(":material/close:", help=f"Remove override for {day}", key=f"{prefix}:drop:{i}",
                      on_click=draft.overrides.pop, args=(i,), disabled=locked)
    if not locked:
        st.button("Add override", key=f"{prefix}:add_day", on_click=draft.add_day, args=(start,))


def materials_view(plans, key, work, approved, revision, draft, *, recorded=False):
    locked_files = bool(approved or recorded)
    prefix = f"materials:{key}:{approved.id if approved else 0}:{revision}"
    left, right = st.columns([1.6, 1], gap="medium")
    with left, st.container(border=True, key="panel_materials"):
        st.subheader("Course materials")
        st.caption("PrepPilot reads each selected file locally. Add one outline per course and any past papers.")
        for i, name in draft.names.items():
            upload_row(draft, prefix, f"outline_{i}", f"{name or 'Course'} outline",
                       saved=bool(work and name in {c.name for c in work.verified.courses}),
                       disabled=locked_files)
            upload_row(draft, prefix, f"papers_{i}", f"{name or 'Course'} past papers", multiple=True,
                       saved=bool(work and name in work.papers), disabled=locked_files)
        if not locked_files:
            with st.popover("Manage courses"):
                for position, (i, name) in enumerate(draft.names.items(), start=1):
                    widget = f"{prefix}:name:{i}"
                    st.text_input(f"Course {position} name", name, key=widget,
                                  placeholder="For example, Operating Systems",
                                  on_change=draft.rename_course, args=(i, widget))
                    if len(draft.names) > 1:
                        st.button("Remove course", key=f"{prefix}:remove:{i}",
                                  on_click=draft.remove_course, args=(i,))
                st.button("Add course", key="add_course", on_click=draft.add_course)
        elif approved:
            st.caption("Start a new setup to change course files for an approved workspace.")
    with right, st.container(border=True, key="panel_availability"):
        st.subheader("Daily availability")
        start = max(draft.day, date.today()) if approved and not recorded else draft.day
        availability(draft, prefix, start, recorded)
    if recorded:
        return
    with st.container(border=True, key="panel_materials_save"):
        note, link, action = st.columns([3.2, 1.2, 1.35], vertical_alignment="center")
        note.caption("Saved availability applies to the next draft.")
        with link:
            nav_button("Open Datesheet", "Datesheet", key="materials_datesheet")
        if action.button("Save availability", type="primary", key="save_availability"):
            days = dict(draft.overrides.values())
            if draft.hours is None:
                st.error("Enter your usual study hours.")
            elif len(days) != len(draft.overrides):
                st.error("Choose each override date only once.")
            else:
                try:
                    if work and (draft.hours, days) != (work.usual_hours, work.overrides):
                        updated = work.model_copy(update={"usual_hours": draft.hours, "overrides": days})
                        plans.save_inputs(key, approved.id if approved else None, revision, updated)
                    draft.saved_availability = draft.hours, days
                    if draft.flow:
                        draft.flow.setup = draft.flow.setup.model_copy(
                            update={"usual_hours": draft.hours, "overrides": days})
                    st.session_state.workspace_notice = "Availability saved for the next draft."
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))


def extract(draft, setup):
    flow = Coordinator(setup)
    flow.steps.append(Step(agent="Document processing", attempt=1, model=None, tokens=None,
                           elapsed_ms=sum(f.elapsed_ms for group in draft.files.values() for f in group),
                           error=None))
    with st.status("Extracting exam dates, topics and marks…") as progress:
        try:
            flow.extract(Gemini(Transcript))
        except Exception as error:
            progress.update(label="Extraction failed", state="error")
            st.error(str(error) if isinstance(error, RuntimeError) else
                     "Gemini did not return usable exam details. Retry using the files already selected.")
        else:
            draft.flow = flow
            draft.exams = {course.name: (course.exam_date, course.exam_time)
                           for course in flow.transcript.courses}
            draft.exams_confirmed = False
            draft.source_dirty = False
            st.session_state.workspace_notice = "Extraction complete. Review and save the exam details."
            st.rerun()
