"""Draft preview, review evidence and explicit approval actions."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import json
import re

import streamlit as st

from preppilot.agents.reviewer import bottlenecks
from preppilot.agents.scheduler import Draft, topics, exams
from preppilot.plans import Plans
from preppilot.ui.today import today_view
from preppilot.ui.replanning import changes, comparison
from preppilot.workflow.replanning import prepare_change
from preppilot.ui.calendar import calendar_panel
from preppilot.services.gemini import Gemini
from preppilot.storage import Store, Workspace
from preppilot.workflow.planning import Proposal, generate_plan


def schedule(work: Workspace, draft: Draft):
    tasks, papers = topics(work), exams(work)
    days = defaultdict(list)
    for block in draft.sessions:
        days[block.day].append(block)
    for day, blocks in sorted(days.items()):
        used = sum(b.hours for b in blocks)
        with st.container(border=True):
            st.markdown(f"**{day:%a, %d %b}** &nbsp; {used:g} / {work.hours_on(day):g} h")
            for block in blocks:
                row = tasks.get(block.task)
                course = papers.get(block.task)
                if row:
                    name = f"{row.course} / {row.topic}"
                    reason = row.reason
                elif course:
                    name = f"{course.name} / Past paper"
                    reason = f"Practice before the exam on {course.exam_date}."
                    if course.name not in work.papers:
                        reason += " Bring a practice paper. None was uploaded."
                else:
                    name, reason = block.task, "Unrecognized task"
                label, hours = st.columns([4, 1])
                label.text(f"{block.kind.title()}   {name}", help=reason)
                hours.write(f"{block.hours:g} h")


def preview(work: Workspace, proposal: Proposal):
    names = {key: f"{row.topic} ({row.course})" for key, row in topics(work).items()}
    names.update({key: course.name for key, course in exams(work).items()})

    def explain(issue):
        return re.sub(r"\b[TP]\d+\b", lambda m: names.get(m[0], m[0]), issue)

    final = proposal.final
    if proposal.comment:
        st.caption("Requested changes")
        st.text(proposal.comment)
    left, right = st.columns([3, 2])
    with right:
        with st.container(border=True):
            st.subheader("Reviewer report")
            st.caption(f"Round {len(proposal.rounds)} of 3")
            report = final.report
            if report:
                if report.passed:
                    st.success("All topics, revisions, practice, hours and deadlines checked.")
                else:
                    st.error("Review failed. This version cannot be approved.")
                st.write(f"Study coverage **{report.covered} / {len(work.ranking)}**")
                st.write(f"Required **{report.required:g} h** / available **{report.capacity:g} h**")
                st.write(f"Scheduled **{report.scheduled:g} h**")
                if report.omitted:
                    st.warning("Omitted, lowest priority first: " + ", ".join(report.omitted))
                for issue in report.issues:
                    st.text(explain(issue))
            else:
                st.error("No usable draft returned in the last round. Retry generation.")
        with st.expander("Review history"):
            for i, attempt in enumerate(proposal.rounds, 1):
                st.write(f"**Round {i}**")
                for step in attempt.steps:
                    usage = f" / {step.tokens} tokens" if step.tokens is not None else ""
                    st.text(f"{step.agent} / {step.elapsed_ms} ms{usage} / {step.error or 'Completed'}")
                if attempt.report:
                    for issue in attempt.report.issues:
                        st.text(explain(issue))
    with left:
        if final.draft:
            schedule(work, final.draft)


def planner(store: Store, key: int):
    plans = Plans(store)
    work = plans.active_work(key)
    history = plans.history(key)
    latest = history[0] if history else None
    approved = next((row for row in history if row.status == "approved"), None)
    pending = latest and latest.status == "draft"
    if approved:
        today_view(plans, work, approved)
        if not work.practice:
            calendar_panel(plans, approved)
        updates = changes(plans, approved, work, latest if pending else None)
        if pending and latest.proposal.change:
            comparison(approved.proposal.final.draft, latest.proposal, work)
    st.header("Revision plan")
    st.caption("Gemini receives topics, study estimates, exam dates, availability and your comments. "
               "Each topic gets two 15-minute revisions. Each course gets one hour of practice.")
    for problem in bottlenecks(work):
        st.warning(problem)
    for course in work.verified.courses:
        if course.name not in work.papers:
            st.caption(f"Bring a practice paper for {course.name}. No past paper was uploaded.")
    if approved:
        st.success(f"Current approved plan #{approved.id} is saved locally.")
        if latest.id != approved.id:
            with st.expander("View current approved plan"):
                schedule(work, approved.proposal.final.draft)
    if latest:
        st.subheader(f"Plan #{latest.id} / {latest.status.title()}")
        preview(latest.proposal.change.work if latest.proposal.change else work, latest.proposal)
        if latest.comment:
            st.text(latest.comment)
    if len(history) > 1:
        with st.expander("Earlier versions"):
            for row in history[1:]:
                st.write(f"**#{row.id} / {row.status.title()}**")
                if row.comment:
                    st.text(row.comment)
                if row.proposal.final.draft:
                    source = row.proposal.change.work if row.proposal.change else store.load(key)
                    schedule(source, row.proposal.final.draft)

    comment = st.text_area("Comments or requested changes", key=f"change_{key}_{latest.id if latest else 0}",
                           placeholder="For example, move practice away from Friday.")
    previous = latest.proposal.final.draft if latest else None
    label = "Edit and review" if previous and pending else "Generate plan"
    if approved:
        label = "Re-plan remaining work"
    actions = st.columns(3)
    generate = actions[0].button(label, type="primary", key="plan_generate")
    if pending:
        reject = actions[1].button("Keep current" if approved else "Reject", key="plan_reject")
        passed = latest.proposal.final.report and latest.proposal.final.report.passed
        approve = actions[2].button("Approve new" if approved else "Approve", disabled=not passed, key="plan_approve")
        if approve or reject:
            try:
                plans.decide(key, latest.id, approve, comment)
            except ValueError as error:
                st.error(str(error))
                return
            st.rerun()
    if generate:
        if not approved and pending and previous and not comment.strip() and latest.proposal.final.report.passed:
            st.warning("Describe the change you want before requesting an edit.")
            return
        with st.spinner("Scheduling and checking your plan. Up to three rounds..."):
            try:
                change = None
                if approved:
                    change = prepare_change(approved.id, work, plans.progress(approved.id),
                                            date.today(), **updates)
                    if not pending:
                        previous = approved.proposal.final.draft
                result = generate_plan(work, Gemini(Draft), previous, comment.strip(), change)
            except ValueError as error:
                st.error(str(error))
                return
            except RuntimeError as error:
                st.error(str(error))
                return
            except Exception:
                st.error("Could not generate a plan. Check the Gemini configuration and try again.")
                return
            plans.save(key, result)
        st.rerun()

def recorded_plans():
    st.title("Recorded plans")
    choice = st.radio("Recorded TC001 runs", ["Original", "One extra hour on January 9",
                                              "Missed study and re-planning"], horizontal=True)
    if choice == "Missed study and re-planning":
        path = Path(__file__).resolve().parents[2] / "examples/TC001-replan.json"
        record = json.loads(path.read_bytes())
        proposal = Proposal.model_validate(record["proposal"])
        work = proposal.change.work
        st.caption("Recorded Gemini re-plan using a synthetic starting schedule. No API calls.")
        st.success("Four hours of Deadlocks stayed completed. The replacement passed on round three.")
        comparison(Draft.model_validate(record["original"]), proposal, work)
        preview(work, proposal)
        return
    st.subheader("Can one extra hour change the plan?")
    st.write("Operating Systems needs nine hours of study before January 10. "
             "January 10 and 11 are the last two revision days before the exam.")
    filename = "TC001-original.json" if choice == "Original" else "TC001-extra-hour.json"
    record = json.loads((Path(__file__).resolve().parents[2] / "examples" / filename).read_bytes())
    work = Workspace.model_validate(dict(record["workspace"], steps=[]))
    proposal = Proposal.model_validate(record["proposal"])
    st.caption("Recorded Gemini responses with fixed TC001 inputs. Sample rating edits do not "
               "change these results. Viewing them uses no API calls.")
    preview(work, proposal)
