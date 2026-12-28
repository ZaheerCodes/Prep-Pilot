"""The shared Schedule viewer for the agenda, draft review and history."""
from collections import Counter
from datetime import date
import re

import streamlit as st

from preppilot.agents.reviewer import bottlenecks
from preppilot.agents.scheduler import Draft, exams, topics
from preppilot.services.gemini import Gemini
from preppilot.ui.layout import badge, nav_button, navigate, table
from preppilot.workflow.planning import MAX_ROUNDS, generate_plan
from preppilot.workflow.replanning import prepare_change


def block_label(work, block):
    row = topics(work).get(block.task)
    course = exams(work).get(block.task)
    if row:
        return f"{row.topic} / {row.course}" + (" / Revision" if block.kind == "revision" else "")
    return f"Past paper / {course.name}" if course else block.task


def can_approve(version):
    report = version.proposal.final.report if version else None
    return bool(report and report.passed and version.proposal.final.draft)


def review_status(version):
    return "Review passed" if can_approve(version) else "Review failed"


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
                 "Gemini did not return a usable draft. Try again when the service is available.")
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


def generate_and_save(plans, key, work, revision, active=None, previous=None, comment="", staged=None):
    with st.status("Gemini is scheduling. The Reviewer checks the draft next.") as status:
        try:
            change = None
            if active:
                change = prepare_change(
                    active.id, work, plans.progress(active.id), date.today(),
                    hours=staged.usual_hours, overrides=staged.overrides, replace_overrides=True,
                    dates={c.name: c.exam_date for c in staged.verified.courses},
                    times={c.name: c.exam_time for c in staged.verified.courses},
                    quizzes={(c.name, t.name): t.quiz_score for c in staged.verified.courses for t in c.topics},
                )
                previous = previous or active.proposal.final.draft
            proposal = generate_plan(work, Gemini(Draft), previous, comment, change)
            proposal = proposal.model_copy(update={"inputs": None if active else work,
                                                   "input_revision": revision})
            plans.save(key, proposal)
        except (ValueError, RuntimeError) as error:
            status.update(label="Could not generate a draft", state="error")
            st.error(str(error))
        except Exception:
            status.update(label="Could not generate a draft", state="error")
            st.error("Check the Gemini configuration and try again. Your saved inputs are still available.")
        else:
            status.update(label="Draft and review saved", state="complete")
            navigate("Schedule", "draft")
            st.rerun()


def agenda(key, version, work, marks, plans=None, *, upcoming=False, historical=False, read_only=False):
    """Render the same session rows for each agenda scope."""
    today = date.today()
    state = st.session_state
    draft = version.proposal.final.draft if version else None
    blocks = sorted(draft.sessions, key=lambda s: s.day) if draft else []
    view_key = f"agenda_scope:{key}"
    scopes = state.setdefault("agenda_scopes", {})
    with st.container(border=True, key="panel_schedule_agenda"):
        title, control, study_day = st.columns([2.6, 1.5, 1.5], vertical_alignment="center")
        title.subheader("Draft agenda" if version and version.status == "draft" else "Agenda")
        if upcoming:
            scope = "Upcoming"
        elif historical or read_only or (version and version.status == "draft"):
            scope = "All dates"
        else:
            scope = control.segmented_control(
                "Agenda scope", ["Today", "All dates"], default=scopes.get(key, "Today"),
                required=True, key=view_key, label_visibility="collapsed")
            scopes[key] = scope
        if scope == "Today":
            blocks = [session for session in blocks if session.day == today]
            study_day.caption(today.strftime("%A, %d %B %Y"))
        elif scope == "Upcoming":
            blocks = [session for session in blocks if session.day >= today]
        if scope != "Today":
            if blocks:
                start, end = blocks[0].day, blocks[-1].day
                study_day.caption(f"{start:%d %b %Y} to {end:%d %b %Y}" if start != end else f"{start:%d %B %Y}")
            elif not version:
                study_day.caption("No plan yet")
        if not blocks:
            empty = ("No study sessions yet." if not version else
                     f"No study sessions {('today' if scope == 'Today' else 'in this view')}.")
            table(("Date", "Study session", "Hours", "Progress"), [], empty=empty)
            if not version:
                st.caption("Study sessions and check-ins will appear here after you approve a plan.")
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
        if read_only or historical or upcoming or plans is None:
            st.dataframe(rows, hide_index=True, height=height, column_config=columns)
            return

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
            return
        name, actions = st.columns([3.1, 1.9], vertical_alignment="center")
        name.write(f"**Selected session**  {block_label(work, selected)}")
        if selected.day > today:
            actions.caption("Check-ins open on the study day.")
            return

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
        st.caption(f"{len(proposal.change.completed)} completed sessions carry over on approval.")


def input_links():
    left, center, right = st.columns(3)
    with left:
        nav_button("Edit exam details", "Datesheet", key="schedule_exams")
    with center:
        nav_button("Edit availability", "Materials & hours", key="schedule_availability")
    with right:
        nav_button("Edit topics", "Topics", key="schedule_topics")


def version_history(key, versions, approved, pending):
    state = st.session_state
    st.subheader("Version history")
    rows = []
    for version in versions:
        decision = {"approved": "Approved / active", "draft": review_status(version),
                    "rejected": "Rejected", "superseded": "Superseded"}[version.status]
        if version.status == "superseded" and version.decision == "approved":
            decision = "Approved / replaced"
        report = version.proposal.final.report
        notes = version.comment or version.proposal.comment or {
            "approved": "Current schedule",
            "rejected": "Declined by student",
            "draft": "Waiting for approval" if can_approve(version) else
                     (report.issues[0] if report and report.issues else "No usable draft"),
        }.get(version.status, "")
        rows.append({"Version": f"Plan #{version.id}", "Decision": decision, "Notes": notes})
    if rows:
        selection = st.dataframe(rows, hide_index=True, key=f"history:{key}:{tuple(v.id for v in versions)}",
                                 on_select="rerun", selection_mode="single-row")
        chosen = selection.selection.rows
        if st.button("Open selected version", disabled=not chosen):
            state.history_version = versions[chosen[0]].id
            navigate("Schedule", "version")
            st.rerun()
    left, right, _ = st.columns([1.4, 1.4, 3])
    with left:
        nav_button("Open active plan" if approved else "Back to agenda", "Schedule", "active", key="history_active")
    if pending:
        with right:
            nav_button("Open draft review", "Schedule", "draft", key="history_draft")
    st.caption("Check-ins are available when viewing the active approved plan.")


def draft_review(plans, key, view, active, initial, baseline, staged, revision, blocked, *, original=None):
    proposal = view.proposal
    work = proposal.workspace_inputs(initial)
    recorded = plans is None
    read_only = recorded or view.status != "draft"
    current = active is not None
    stale = not read_only and (revision != (proposal.input_revision or 0)
                               or (proposal.change and (not active or proposal.change.base != active.id)))
    if not read_only and proposal.change and not stale:
        marks = plans.progress(active.id)
        expected = {session: "Studied" for session in proposal.change.completed}
        expected.update({session: "Not studied" for session in proposal.change.missed})
        stale = marks != expected
    with st.container(border=True, key="panel_draft_versions"):
        st.subheader("Plan versions")
        left, middle, right = st.columns([1.4, 1.6, 1.1], vertical_alignment="center")
        with left:
            if proposal.change:
                badge(f"Plan #{proposal.change.base} / {'Active' if current and active.id == proposal.change.base else 'Base'}",
                      "green" if current and active.id == proposal.change.base else "grey")
            else:
                badge(f"Plan #{active.id} / Active" if active else "No approved plan", "green" if active else "grey")
        with middle:
            badge(f"Draft #{view.id} / {review_status(view)}", "green" if can_approve(view) else "red")
        with right:
            nav_button("Recorded scenarios" if recorded else ("Open active plan" if active else "Back to agenda"),
                       "Practice" if recorded else "Schedule", "active", key="draft_active")
    if proposal.change and proposal.final.draft and (original or active):
        with st.container(border=True, key="panel_draft_diff"):
            st.subheader("Draft changes")
            comparison(original or active.proposal.final.draft, proposal, work)
    elif can_approve(view):
        agenda(key, view, work, {}, read_only=True)
    with st.container(border=True, key="panel_draft_report"):
        if not can_approve(view):
            st.subheader("Draft review")
        reviewer_report(work, proposal)
        if not read_only and not can_approve(view):
            input_links()
        if not can_approve(view) and proposal.final.draft:
            with st.expander("Inspect draft agenda"):
                agenda(key, view, work, {}, read_only=True)
    if read_only:
        return
    if stale or blocked:
        st.warning("Review updated inputs and generate a new draft before approval.")
    elif can_approve(view):
        st.caption("Approving this draft activates it for check-ins. Calendar sync is a separate action.")

    with st.container(border=True, key="panel_draft_actions"):
        request, reject, approve = st.columns([1.4, 1.35, 1.4], vertical_alignment="center")
        edit_mode = request.toggle("Request changes", key=f"edit:{view.id}", disabled=blocked)
        reason = ""
        if current:
            rejected = reject.button("Keep current", key="replan_reject")
        else:
            with reject, st.popover("Reject draft"):
                reason = st.text_input("Reason (optional)", key=f"reason:{view.id}")
                rejected = st.button("Reject this draft", key="plan_reject")
        accepted = approve.button("Approve replacement" if current else "Approve plan",
                                  key="replan_approve" if current else "plan_approve",
                                  type="primary", disabled=not can_approve(view) or stale or blocked)
        if accepted or rejected:
            try:
                plans.decide(key, view.id, accepted, reason if rejected else "")
                if accepted:
                    notice = "Replacement approved." if current else "Plan approved."
                else:
                    notice = "Current plan kept." if current else "Draft rejected."
                st.session_state.workspace_notice = notice
                navigate("Schedule", "active")
                st.rerun()
            except ValueError as error:
                st.error(str(error))
        if edit_mode or stale or not can_approve(view):
            comment = st.text_area("What would you like to change?", key=f"change:{view.id}") if edit_mode else ""
            if st.button("Generate replacement" if current else "Generate revised draft", key="plan_generate",
                         type="primary", disabled=blocked or (edit_mode and not comment.strip())):
                previous = None if stale else proposal.final.draft
                generate_and_save(plans, key, baseline if current else staged, revision, active,
                                  previous, comment.strip(), staged)


def schedule_view(plans, key, initial, baseline, staged, revision, versions, setup):
    state = st.session_state
    mode = state.get("schedule_mode", "default")
    approved = next((v for v in versions if v.status == "approved"), None)
    pending = next((v for v in versions if v.status == "draft"), None)
    blocked = bool(not approved and (setup.source_dirty or (setup.flow and not setup.flow.verified)))

    if mode == "history":
        with st.container(border=True, key="panel_schedule_history"):
            version_history(key, versions, approved, pending)
        return
    if mode == "version":
        selected = next((v for v in versions if v.id == state.get("history_version")), None)
        if selected and selected not in (approved, pending):
            st.info(f"Plan #{selected.id} / {selected.status.title()}. {selected.comment}")
            agenda(key, selected, selected.proposal.workspace_inputs(initial),
                   plans.progress(selected.id), historical=True)
            with st.expander("Reviewer report"):
                reviewer_report(selected.proposal.workspace_inputs(initial), selected.proposal)
            nav_button("Back to history", "Schedule", "history", key="back_history")
            return
        mode = "draft" if selected and selected == pending else "active"
    if pending and (mode == "draft" or (mode == "default" and not approved)):
        draft_review(plans, key, pending, approved, initial, baseline, staged, revision, blocked)
        return

    marks = plans.progress(approved.id) if approved else {}
    missed = sum(status == "Not studied" for status in marks.values())
    if approved:
        today = date.today()
        today_blocks = [s for s in approved.proposal.final.draft.sessions if s.day == today]
        completed = [b for b in today_blocks if marks.get(b) == "Studied"]
        with st.container(border=True, key="panel_schedule_status"):
            status, history = st.columns([4, 1.3], vertical_alignment="center")
            with status:
                st.subheader(f"Plan #{approved.id} approved")
                badge("Active", "green")
                st.caption(f"{len(completed)} of {len(today_blocks)} sessions complete / "
                           f"{sum(b.hours for b in completed):g} of {sum(b.hours for b in today_blocks):g} study hours today"
                           if mode != "upcoming" else "Upcoming study days eligible for Calendar sync")
            with history:
                nav_button("Review history", "Schedule", "history", key="schedule_history")
                if pending:
                    nav_button("Review draft", "Schedule", "draft", key="schedule_draft")
    else:
        with st.container(border=True, key="panel_schedule_inputs_summary"):
            ready = bool(staged and not blocked)
            title, history = st.columns([4, 1.3], vertical_alignment="center")
            title.subheader("Inputs ready" if ready else "Set up your inputs")
            with history:
                if versions:
                    nav_button("Review history", "Schedule", "history", key="schedule_history")
            slots = st.columns(3)
            has_datesheet = any(item.text for item in setup.files.get("datesheet", []))
            materials_ready = all(name and any(item.text for item in setup.files.get(f"outline_{i}", []))
                                  for i, name in setup.names.items())
            summaries = [
                ("Datesheet", f"{len(staged.verified.courses)} exams confirmed" if ready else
                 ("Text ready" if has_datesheet else "Upload exam file")),
                ("Materials & hours", "Required files ready" if ready or materials_ready else "Add outlines and availability"),
                ("Topics", f"{len(staged.ranking)} topics confirmed" if ready else "Check after extraction"),
            ]
            for slot, (page, label) in zip(slots, summaries):
                with slot:
                    nav_button(page, page, key=f"input_link:{page}")
                    st.caption(label)
    agenda(key, approved, baseline, marks, plans, upcoming=mode == "upcoming")
    if mode == "upcoming" and approved:
        nav_button("Back to Calendar", "Calendar sync", key="back_calendar", primary=True)
        return
    if missed:
        st.warning(f"{missed} missed {'session saved' if missed == 1 else 'sessions saved'}. "
                   "Generate a replacement when you are ready.")
    if approved and mode == "inputs":
        with st.container(border=True, key="panel_schedule_staged"):
            st.subheader("Plan inputs")
            changes = []
            active_exams = [(c.name, c.exam_date, c.exam_time) for c in baseline.verified.courses]
            staged_exams = [(c.name, c.exam_date, c.exam_time) for c in staged.verified.courses]
            if staged_exams != active_exams:
                changes.append("Exam details")
            if (staged.usual_hours, staged.overrides) != (baseline.usual_hours, baseline.overrides):
                changes.append("Availability")
            if staged.verified != baseline.verified and any(
                {(t.name, t.quiz_score) for t in a.topics} != {(t.name, t.quiz_score) for t in b.topics}
                for a, b in zip(baseline.verified.courses, staged.verified.courses, strict=True)
            ):
                changes.append("Quiz scores")
            if changes:
                st.info(", ".join(changes) + " saved for the next draft.")
            else:
                st.caption("Open the relevant input page to make a change.")
            input_links()
    with st.container(border=True, key="panel_schedule_actions"):
        if approved:
            note, calendar, action = st.columns([3.4, 1.45, 1.7], vertical_alignment="center")
            note.caption(f"Plan #{approved.id} stays active during draft review.")
            with calendar:
                if mode == "inputs":
                    nav_button("Back to agenda", "Schedule", "active", key="inputs_back")
                elif missed:
                    nav_button("Change plan inputs", "Schedule", "inputs", key="schedule_inputs")
                elif not baseline.practice:
                    nav_button("Sync to Calendar", "Calendar sync", key="schedule_calendar")
            with action:
                if mode == "inputs" or missed:
                    if st.button("Generate replacement", key="replan_generate", type="primary"):
                        generate_and_save(plans, key, baseline, revision, approved, staged=staged)
                else:
                    nav_button("Change plan inputs", "Schedule", "inputs", key="schedule_inputs", primary=True)
        elif staged and not blocked:
            st.info("Gemini uses your confirmed inputs. The Reviewer checks the result in up to three rounds.")
            if pending:
                nav_button("Review draft", "Schedule", "draft", key="schedule_draft", primary=True)
            elif st.button("Generate draft", key="plan_generate", type="primary"):
                generate_and_save(plans, key, staged, revision)
        else:
            materials, _ = setup.build()
            if setup.flow and not setup.source_dirty and setup.exams_confirmed:
                page, label, hint = (("Topics", "Review topics", "Rate and save your topics.") if setup.saved_availability
                                     else ("Materials & hours", "Save availability", "Set the hours you can study."))
            elif not any(item.text for item in setup.files.get("datesheet", [])):
                page, label, hint = "Datesheet", "Add datesheet", "Upload a readable datesheet."
            elif materials is None and not (setup.flow and not setup.source_dirty):
                page, label, hint = "Materials & hours", "Add course materials", "Add a readable outline for each course."
            else:
                page, label, hint = "Datesheet", "Open Datesheet", "Extract or confirm your exam dates and times."
            note, action = st.columns([4.5, 1.6], vertical_alignment="center")
            note.write(hint)
            with action, st.container(horizontal_alignment="right"):
                nav_button(label, page, key="next_input", primary=True)
