"""The live Schedule screen, schedule updates, and read-only history."""
from collections import Counter
from datetime import date
import sqlite3

import streamlit as st

from preppilot.agents.reviewer import bottlenecks
from preppilot.agents.scheduler import Draft, exams, topics
from preppilot.services.gemini import Gemini
from preppilot.ui.layout import MARK_TODAY, table
from preppilot.ui.schedule_board import format_issue, schedule_board, schedule_report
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
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            status.update(label="Schedule could not be saved", state="error")
            return None, str(error)
        except Exception:
            status.update(label="Schedule could not be created", state="error")
            return None, "Check the Gemini configuration and try again. Your saved inputs are still available."
        if not passes_review(proposal):
            status.update(label="Schedule needs changes", state="error")
            return proposal, ""
        status.update(label="Schedule active", state="complete")
        if active and st.session_state.page == "Schedule":
            st.session_state.schedule_overview = key
        st.session_state.workspace_notice = "Schedule updated." if active else "Schedule created."
        st.rerun()


def historical_agenda(version, work, marks):
    """Keep the read-only table and review information in Schedule History."""
    draft = version.proposal.final.draft
    blocks = sorted(draft.sessions, key=lambda s: s.day) if draft else []
    today = date.today()
    with st.container(border=True, key="panel_schedule_agenda"):
        title, controls = st.columns([1, 2], vertical_alignment="center")
        title.subheader("Draft agenda" if version.status == "draft" else "Agenda", anchor=False)
        with controls, st.container(key="schedule_agenda_controls", horizontal=True,
                                    horizontal_alignment="right", vertical_alignment="center", gap="small"):
            if blocks:
                start, end = blocks[0].day, blocks[-1].day
                st.caption(f"{start:%d %b %Y} to {end:%d %b %Y}" if start != end else f"{start:%d %B %Y}")
        if not blocks:
            table(("Date", "Study session", "Hours", "Progress"), [], empty="No study sessions in this view.")
            return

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
        st.dataframe(rows, hide_index=True, height=height, column_config=columns)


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
        historical_agenda(selected, work, marks)
        with st.expander("Reviewer report"):
            reviewer_report(work, selected.proposal)


def recorded_schedule(key, version, work, original):
    proposal = version.proposal
    if version.status == "approved":
        schedule_board(key, version, work)
        with st.expander("Reviewer report"):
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


def update_blockers(staged):
    if staged.pending_courses == () or (staged.pending_exams is None and staged.pending_courses is None):
        return []
    messages = []
    if staged.pending_exams is not None or any(not day for day, _ in staged.exam_details.values()):
        messages.append("Enter the missing exam dates in Datesheet.")
    if staged.pending_courses and any(not course.topics for course in staged.pending_courses):
        messages.append("Add an outline for each course in Courses.")
    if staged.pending_courses and any(topic.rating is None for course in staged.pending_courses for topic in course.topics):
        messages.append("Rate topics in Courses.")
    return messages or ["Complete your course and exam details before updating."]


def resolve_changes(plans, active, baseline, staged, revision, missed, decision):
    """Share the same validation, discard and approval path across all entry points."""
    try:
        marks = plans.progress(active.id) if decision == "apply" else {}
        if decision == "discard":
            plans.discard_schedule_changes(active, revision, missed)
            st.session_state.workspace_notice = "Schedule changes discarded."
        elif staged.pending_courses == ():
            plans.clear_empty_schedule(active.workspace, active.id, revision, staged)
            st.session_state.workspace_notice = "Schedule cleared."
        elif any(block.day == date.today() and block not in marks
                 for block in active.proposal.final.draft.sessions):
            st.session_state.workspace_notice = MARK_TODAY
            st.rerun()
        elif blockers := update_blockers(staged):
            return None, " ".join(blockers)
        else:
            return generate_schedule(plans, active.workspace, baseline, revision, active, staged)
    except (ValueError, RuntimeError, sqlite3.Error) as error:
        return None, str(error)
    st.rerun()


def update_failure_message(staged, proposal, message):
    if proposal:
        report = proposal.final.report
        issues = report.issues if report and report.issues else bottlenecks(staged)
        message = " ".join(format_issue(staged, issue) for issue in issues)
    return message or "The schedule did not pass review. Please try again."


@st.dialog("Update Schedule")
def schedule_update_dialog(plans, active, baseline, staged, revision, missed, changes):
    if st.session_state.get("schedule_update_keep"):
        st.rerun()
    table(("Change", "Before", "Now"), changes)
    blockers = update_blockers(staged)
    for message in blockers:
        st.caption(message)
    # A successful update reruns the app. On failure, offer a way back to editing
    # without putting Discard in the same dialog as the error.
    retry = st.session_state.get("schedule_update_apply", False)
    if retry:
        failure = resolve_changes(plans, active, baseline, staged, revision, missed, "apply")
        st.info("Your current schedule is still active. Your changes are pending.")
        show_schedule_failure(staged, *failure)
    else:
        st.caption("Discard restores the inputs used by the active schedule and keeps your check-ins.")
        if staged.pending_courses == ():
            st.caption("Updating will clear the active schedule and keep its check-ins in Schedule History.")
    with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
        if retry:
            st.button("Keep changes", key="schedule_update_keep")
        elif st.button("Discard changes", key="schedule_update_discard"):
            failure = resolve_changes(plans, active, baseline, staged, revision, missed, "discard")
            show_schedule_failure(staged, *failure)
        st.button("Try again" if retry else "Update Schedule", key="schedule_update_apply",
                  type="primary", disabled=bool(blockers))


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


def active_schedule(plans, key, work, active, revision, staged):
    state = st.session_state
    missed = plans.pending_misses(active.id)
    changes = schedule_changes(work, staged, missed)
    request = state.pop("schedule_request", None)
    decision = None
    if request:
        if request[:3] == (active.id, revision, missed) and changes:
            decision = request[3]
        else:
            state.workspace_error = "Your schedule changed. Review the latest changes and try again."
    stamp = (key, active.id, revision, missed)
    saved = state.get("schedule_update_failure")
    failure = saved[1] if saved and saved[0] == stamp and changes and not decision else None
    if not failure:
        state.pop("schedule_update_failure", None)
    schedule_board(key, active, work, plans=plans, staged=staged, revision=revision, missed=missed,
                   changes=changes, blockers=update_blockers(staged), busy=decision,
                   failure=" ".join(failure["details"]) if failure else None, report=failure)
    if decision:
        proposal, message = resolve_changes(plans, active, work, staged, revision, missed, decision)
        state.schedule_update_failure = stamp, schedule_report(staged, proposal, message)
        st.rerun()


def schedule_view(plans, key, baseline, staged, active, revision, versions, setup):
    if active:
        active_schedule(plans, key, baseline, active, revision, staged)
        return
    work = staged
    state = st.session_state
    state.pop("schedule_request", None)
    state.pop("schedule_update_failure", None)
    ready = setup_ready(work, setup)
    if ready:
        note = "Your inputs are ready for scheduling."
    elif work and work.pending_exams is not None:
        note = "Add complete exam details in Datesheet to create a new schedule."
    else:
        note = "Add your datesheet, rate your topics in Courses, and set your availability in Study Hours."
    stamp = key, revision
    retry = state.pop("schedule_retry_request", None) == stamp
    issues = state.setdefault("initial_schedule_issues", {})
    failure = issues.get(stamp) if ready and not retry else None
    if failure:
        note = "Schedule creation failed. Select Failed to review the problems and try again."
    schedule_board(key, None, work, empty=note, revision=revision,
                   report=schedule_report(work, *failure) if failure else None)
    if not ready or failure:
        return
    if retry:
        issues[stamp] = generate_schedule(plans, key, work, revision)
        st.rerun()
    panel = st.container()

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
