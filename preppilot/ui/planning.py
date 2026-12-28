"""The active agenda, schedule updates, and read-only history."""
from collections import Counter
from datetime import date
import re

import streamlit as st

from preppilot.agents.reviewer import bottlenecks
from preppilot.agents.scheduler import Draft, exams, topics
from preppilot.services.gemini import Gemini
from preppilot.ui.layout import panel_empty, table, workspace_feedback
from preppilot.ui.schedule_updates import schedule_changes
from preppilot.workflow.planning import MAX_ROUNDS, generate_plan
from preppilot.workflow.replanning import prepare_change


def block_label(work, block):
    row = topics(work).get(block.task)
    course = exams(work).get(block.task)
    if row:
        return f"{row.topic} / {row.course}" + (" / Revision" if block.kind == "revision" else "")
    return f"Past paper / {course.name}" if course else block.task


def passes_review(proposal):
    return bool(proposal.final.draft and proposal.final.report and proposal.final.report.passed)


def review_status(version):
    return "Review passed" if passes_review(version.proposal) else "Review failed"


def format_issue(work, issue):
    names = {key: f"{row.topic} ({row.course})" for key, row in topics(work).items()}
    names.update({key: course.name for key, course in exams(work).items()})
    return re.sub(r"\b[TP]\d+\b", lambda match: names.get(match[0], match[0]), issue)


def reviewer_report(work, proposal):
    final = proposal.final
    report = final.report
    if report and report.passed:
        st.success(f"Reviewer passed in round {len(proposal.rounds)}. "
                   f"{report.covered} topics covered and {report.scheduled:g} h scheduled. "
                   "Hours, revisions and deadlines checked.")
    else:
        first = report.issues[0] if report and report.issues else next(iter(bottlenecks(work)), None)
        st.error(format_issue(work, first) if first else
                 "Gemini did not return a usable schedule. Try again when the service is available.")
        if report and report.omitted:
            st.warning("Omitted topics: " + ", ".join(report.omitted))
        st.caption(f"Review attempts: {len(proposal.rounds)} of {MAX_ROUNDS}")
    with st.expander("Reviewer details"):
        if proposal.comment:
            st.text(proposal.comment)
        if proposal.change:
            for trigger in proposal.change.triggers:
                st.write(trigger)
        for number, round_ in enumerate(proposal.rounds, start=1):
            st.write(f"**Round {number}**")
            for step in round_.steps:
                st.caption(f"{step.agent} / {step.elapsed_ms} ms / {step.error or 'Completed'}")
            if round_.report:
                for issue in round_.report.issues:
                    st.write(format_issue(work, issue))


def generate_schedule(plans, key, work, revision, active=None, staged=None):
    """Generate and activate a reviewed schedule, or return the failure for a dialog."""
    target = staged if active else work
    if target.pending_exams is not None or target.pending_courses is not None:
        return None, "Complete the exam dates, outlines, and topic ratings before scheduling."
    proposal = None
    action = "Updating schedule" if active else "Creating schedule"
    with st.status(f"{action}…") as status:
        try:
            change = None
            previous = None
            if active:
                change = prepare_change(
                    active.id, work, plans.progress(active.id), date.today(),
                    hours=staged.usual_hours, overrides=staged.overrides, replace_overrides=True,
                    dates={c.name: c.exam_date for c in staged.verified.courses},
                    times={c.name: c.exam_time for c in staged.verified.courses},
                    quizzes={(c.name, t.name): t.quiz_score for c in staged.verified.courses for t in c.topics},
                    sources=staged.sources, staged=staged, previous_change=active.proposal.change,
                )
                previous = active.proposal.final.draft
            proposal = generate_plan(work, Gemini(Draft), previous, change=change)
            proposal = proposal.model_copy(update={"inputs": None if active else work,
                                                   "input_revision": revision})
            version = plans.save(key, proposal)
            if passes_review(proposal):
                plans.decide(key, version, True)
        except (ValueError, RuntimeError) as error:
            status.update(label="Schedule could not be saved", state="error")
            return None, str(error)
        except Exception:
            status.update(label="Schedule could not be created", state="error")
            return None, "Check the Gemini configuration and try again. Your saved inputs are still available."
        if not passes_review(proposal):
            status.update(label="Schedule needs changes", state="error")
            return proposal, ""
        status.update(label="Schedule active", state="complete")
        st.session_state.workspace_notice = "Schedule updated." if active else "Schedule created."
        st.rerun()


def empty_agenda(work, ready):
    if ready:
        note = "Your inputs are ready for scheduling."
    elif work and work.pending_exams is not None:
        note = "Add complete exam details in Datesheet to create a new schedule."
    else:
        note = "Add your datesheet, rate your topics in Courses, and set your availability in Study Hours."
    panel_empty("pp-agenda-art", "No active schedule", note)


def agenda(key, version, work, marks, plans=None, *, upcoming=False, historical=False,
           read_only=False, ready=False, show_feedback=False):
    """Render the same session rows for each agenda scope."""
    today = date.today()
    state = st.session_state
    draft = version.proposal.final.draft if version else None
    blocks = sorted(draft.sessions, key=lambda s: s.day) if draft else []
    view_key = f"agenda_scope:{key}"
    scopes = state.setdefault("agenda_scopes", {})
    panel = st.container(border=True, key="panel_schedule_agenda")
    with panel:
        if version is None:
            st.subheader("Agenda", anchor=False)
            if show_feedback:
                workspace_feedback()
            empty_agenda(work, ready)
            return panel
        title, controls = st.columns([1, 2], vertical_alignment="center")
        title.subheader("Draft agenda" if version.status == "draft" else "Agenda", anchor=False)
        with controls, st.container(key="schedule_agenda_controls", horizontal=True,
                                    horizontal_alignment="right", vertical_alignment="center", gap="small"):
            study_day = st.empty()
            if upcoming:
                scope = "Upcoming"
            elif historical or read_only or version.status == "draft":
                scope = "All days"
            else:
                default = "Today" if scopes.get(key, "Today") == "Today" else "All days"
                scope = st.segmented_control(
                    "Agenda scope", ["Today", "All days"], default=default,
                    required=True, key=view_key, label_visibility="collapsed")
                scopes[key] = scope
        date_label = ""
        if scope == "Today":
            blocks = [session for session in blocks if session.day == today]
            date_label = today.strftime("%A, %d %B %Y")
        elif scope == "Upcoming":
            blocks = [session for session in blocks if session.day >= today]
        if scope != "Today" and blocks:
            start, end = blocks[0].day, blocks[-1].day
            date_label = f"{start:%d %b %Y} to {end:%d %b %Y}" if start != end else f"{start:%d %B %Y}"
        if date_label:
            study_day.caption(date_label)
        if show_feedback:
            workspace_feedback()
        if not blocks:
            empty = f"No study sessions {('today' if scope == 'Today' else 'in this view')}."
            table(("Date", "Study session", "Hours", "Progress"), [], empty=empty)
            return panel

        reviewing = version.status == "draft"
        day_hours = Counter()
        if reviewing:
            for block in blocks:
                day_hours[block.day] += block.hours
        rows = [{
            "Date": block.day.strftime("%d %b"), "Study session": block_label(work, block),
            "Hours": block.hours,
            ("Review" if reviewing else "Progress"): (
                ("Within daily limit" if day_hours[block.day] <= work.hours_on(block.day) + 1e-8
                 else "Over daily limit") if reviewing else
                marks.get(block, "Upcoming" if block.day > today else "Pending"))
        } for block in blocks]
        height = min(345, 38 + 35 * len(rows))
        columns = {"Date": st.column_config.TextColumn(width=100),
                   "Study session": st.column_config.TextColumn(width="large"),
                   "Hours": st.column_config.NumberColumn(width=86),
                   "Progress": st.column_config.TextColumn(width=122),
                   "Review": st.column_config.TextColumn(width=156)}
        if read_only or historical or upcoming or plans is None:
            st.dataframe(rows, hide_index=True, height=height, column_config=columns)
            return panel

        selection_key = f"agenda:{version.id}:{scope}:{state.view_revision}"
        saved = state.setdefault("agenda_selected", {})
        selected = saved.get(version.id)

        def select_session():
            indices = state[selection_key].selection.rows
            if indices:
                saved[version.id] = blocks[indices[0]]
            else:
                saved.pop(version.id, None)

        indices = [blocks.index(selected)] if selected in blocks else []
        st.dataframe(rows, hide_index=True, height=height, key=selection_key, column_config=columns,
                     on_select=select_session, selection_mode="single-row",
                     selection_default={"selection": {"rows": indices}})
        if selected not in blocks:
            st.caption("Select a due session to record its progress.")
            return panel
        name, actions = st.columns([3.1, 1.9], vertical_alignment="center")
        name.write(f"**Selected session**  {block_label(work, selected)}")
        if selected.day > today:
            actions.caption("Check-ins open on the study day.")
            return panel

        def mark(value):
            try:
                plans.mark(version.id, selected, value, today)
                state.workspace_notice = f"{block_label(work, selected)} marked {value}."
            except ValueError as error:
                state.workspace_error = str(error)

        with actions:
            old = marks.get(selected)
            action_group = st.popover("Change status") if old else st.container()
            with action_group:
                yes, no = st.columns(2)
                for slot, value in ((yes, "Studied"), (no, "Not studied")):
                    slot.button(value, key=f"mark:{version.id}:{value}", on_click=mark,
                                args=(value,), disabled=value == old)
    return panel


def comparison(old, proposal, work):
    draft = proposal.final.draft
    if not old or not draft:
        return
    before, after = Counter(old.sessions), Counter(draft.sessions)
    removed, added = before - after, after - before
    changed = sorted({(block.task, block.kind) for block in (*removed, *added)})
    rows = []
    for task, kind in changed:
        def entries(changes):
            return sorted((block for block in changes.elements() if (block.task, block.kind) == (task, kind)),
                          key=lambda block: (block.day, block.hours))

        prior, revised = entries(removed), entries(added)
        name = block_label(work, (prior or revised)[0])

        def description(sessions):
            return ", ".join(f"{session.day:%d %b} ({session.hours:g} h)" for session in sessions)

        if prior and revised:
            details = f"{description(prior)} → {description(revised)}"
        else:
            details = f"Removed {description(prior)}" if prior else f"Added {description(revised)}"
        rows.append((name, details))
    table(("Affected work", "What changed"), rows, empty="The scheduled sessions are the same.")
    if proposal.change and proposal.change.completed:
        st.caption(f"{len(proposal.change.completed)} completed sessions carry over.")


def schedule_history(plans, key, initial, versions):
    with st.container(border=True, key="panel_schedule_history"):
        if not versions:
            st.info("No schedule history yet.")
            return
        rows = []
        for version in versions:
            status = {"approved": "Active", "draft": review_status(version), "rejected": "Discarded",
                      "superseded": "Replaced", "cleared": "Cleared"}[version.status]
            work = version.proposal.workspace_inputs(initial)
            report = version.proposal.final.report
            notes = version.comment or version.proposal.comment
            if not notes and report and report.issues:
                notes = format_issue(work, report.issues[0])
            rows.append({"Schedule": f"#{version.id}", "Status": status, "Notes": notes})
        selection = st.dataframe(
            rows, hide_index=True, key=f"history:{key}:{tuple(v.id for v in versions)}",
            on_select="rerun", selection_mode="single-row",
        )
        st.caption("Select a row to view its sessions and review details.")
    if selection.selection.rows:
        selected = versions[selection.selection.rows[0]]
        work = selected.proposal.workspace_inputs(initial)
        marks = plans.progress(selected.id) if isinstance(key, int) else {}
        agenda(key, selected, work, marks, historical=True)
        with st.expander("Reviewer report"):
            reviewer_report(work, selected.proposal)


def recorded_schedule(key, version, work, original):
    proposal = version.proposal
    if version.status == "approved":
        panel = agenda(key, version, work, {}, read_only=True)
        with panel, st.expander("Reviewer report"):
            reviewer_report(work, proposal)
        return
    with st.container(border=True, key="panel_schedule_agenda"):
        st.subheader("Agenda", anchor=False)
        if original:
            st.subheader("Draft changes")
            comparison(original, proposal, work)
        else:
            st.subheader("Draft review")
        reviewer_report(work, proposal)


def show_schedule_failure(work, proposal, message):
    if message:
        st.error(message)
    elif proposal:
        reviewer_report(proposal.workspace_inputs(work), proposal)


@st.dialog("Schedule could not be created", width="medium")
def creation_issue(plans, key, work, revision, failure):
    if st.button("Retry scheduling", key="schedule_retry", type="primary"):
        failure = generate_schedule(plans, key, work, revision)
        st.session_state.initial_schedule_issues[key, revision] = failure
    show_schedule_failure(work, *failure)
    st.caption("You can adjust your inputs on Datesheet, Courses, or Study Hours.")


@st.dialog("Update Schedule", width="medium")
def schedule_update_dialog(plans, active, baseline, staged, revision, missed, changes):
    table(("Change", "Before", "Now"), changes)
    st.caption("Discard restores the inputs used by the active schedule and keeps your check-ins.")
    empty = staged.pending_courses == ()
    incomplete = not empty and (staged.pending_exams is not None or staged.pending_courses is not None)
    if incomplete:
        if staged.pending_exams is not None or any(not day for day, _ in staged.exam_details.values()):
            st.caption("Enter the missing exam dates in Datesheet.")
        if staged.pending_courses and any(not course.topics for course in staged.pending_courses):
            st.caption("Add an outline for each course in Courses.")
        if staged.pending_courses and any(topic.rating is None for course in staged.pending_courses for topic in course.topics):
            st.caption("Rate topics in Courses.")
    if empty:
        st.caption("Updating will clear the active schedule and keep its check-ins in Schedule History.")
    with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
        discard = st.button("Discard changes", key="schedule_update_discard")
        update = st.button("Update Schedule", key="schedule_update_apply", type="primary", disabled=incomplete)
    if discard:
        try:
            plans.discard_schedule_changes(active, revision, missed)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state.workspace_notice = "Schedule changes discarded."
            st.rerun()
    if update:
        if empty:
            try:
                plans.clear_empty_schedule(active.workspace, active.id, revision, staged)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state.workspace_notice = "Schedule cleared."
                st.rerun()
            return
        proposal, message = generate_schedule(plans, active.workspace, baseline, revision, active, staged)
        st.info("Your current schedule is still active.")
        show_schedule_failure(staged, proposal, message)


def schedule_update_action(plans, active, baseline, staged, revision):
    missed = plans.pending_misses(active.id)
    changes = schedule_changes(baseline, staged, missed)
    if not changes:
        return

    count = len(changes)
    with st.container(key="schedule_update_action"):
        st.html(f'<span class="pp-schedule-update-count" aria-hidden="true">{count}</span>')
        requested = st.button("Update Schedule", key="schedule_update_open", type="primary",
                              help=f"{count} pending {'change' if count == 1 else 'changes'}")
    if requested:
        schedule_update_dialog(plans, active, baseline, staged, revision, missed, changes)


def setup_ready(work, setup):
    return bool(work and work.pending_exams is None and not setup.source_dirty
                and work.pending_courses is None and (not setup.flow or setup.flow.verified))


def schedule_view(plans, key, work, active, revision, versions, setup):
    state = st.session_state
    marks = plans.progress(active.id) if active else {}
    ready = setup_ready(work, setup)
    agenda(key, active, work, marks, plans, ready=ready, show_feedback=True)
    if active or not ready:
        return

    stamp = key, revision
    issues = state.setdefault("initial_schedule_issues", {})
    if stamp not in issues:
        # A previously reviewed initial schedule, including offline Practice,
        # can activate without another request to Gemini.
        existing = next((v for v in versions if v.status == "draft" and not v.proposal.change
                         and (v.proposal.input_revision or 0) == revision), None)
        if existing and passes_review(existing.proposal):
            try:
                plans.decide(key, existing.id, True)
            except ValueError as error:
                issues[stamp] = None, str(error)
            else:
                state.workspace_notice = "Schedule created."
                st.rerun()
        elif existing:
            issues[stamp] = existing.proposal, ""
        else:
            with panel:
                issues[stamp] = generate_schedule(plans, key, work, revision)
            st.rerun()

    shown = state.setdefault("initial_schedule_issue_shown", set())
    with panel:
        requested = st.button("Review scheduling issue", key="schedule_issue_review")
    if stamp not in shown or requested:
        shown.add(stamp)
        creation_issue(plans, key, work, revision, issues[stamp])
