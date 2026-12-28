"""PrepPilot desktop dashboard. Run with streamlit run app.py."""
import os
from pathlib import Path

import streamlit as st

from preppilot.plans import Plans
from preppilot.storage import Store
from preppilot.ui.calendar import calendar_panel
from preppilot.ui.dashboard import SCENARIOS, load_recording, practice_view
from preppilot.ui.datesheet import datesheet_view
from preppilot.ui.evaluation import evaluation
from preppilot.ui.layout import badge, heading, sidebar
from preppilot.ui.planning import agenda, draft_review, reviewer_report, schedule_view
from preppilot.ui.reader import topics_view
from preppilot.ui.setup import current_draft, materials_view

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="PrepPilot", page_icon=":material/flight_takeoff:",
                   layout="wide", initial_sidebar_state="expanded")
st.html(ROOT / "preppilot/ui/styles.css")

store = Store(Path(os.getenv("PREPPILOT_DB", ROOT / "data/preppilot.sqlite")))
plans = Plans(store)
choices = {key: f"#{key} / {label}" for key, label in store.choices().items()}
choices.update({key: f"Sample / {title}" for key, (title, _, _) in SCENARIOS.items()})
state = st.session_state
state.setdefault("page", "Schedule")
state.setdefault("schedule_mode", "default")
state.setdefault("view_revision", 0)
state.setdefault("workspace", next((key for key in choices if isinstance(key, int)), None))
if state.workspace not in choices:
    state.workspace = None
pages = {
    "Schedule": ("Study schedule", "View study sessions, check in and review drafts."),
    "Datesheet": ("Datesheet", "Manage the exam file and verify exam dates and times."),
    "Materials & hours": ("Materials and study hours", "Add course outlines and past papers, and set your availability."),
    "Topics": ("Topics and priorities", "Confirm topics, update quiz scores and adjust study estimates."),
    "Calendar sync": ("Calendar sync", "Send upcoming study days from the approved plan to Google Calendar."),
    "Practice": ("Practice", "Choose an offline example to open in the shared Schedule workspace."),
    "Evaluation": ("Evaluation", "Configure a research batch and inspect its results."),
}
if state.page not in pages:
    state.page = "Schedule"

key = state.workspace
recorded = key in SCENARIOS
original = None
if recorded:
    initial, example, original = load_recording(key)
    versions = [example]
else:
    initial = store.load(key) if key is not None else None
    versions = plans.history(key) if key is not None else []
approved = next((row for row in versions if row.status == "approved"), None)
baseline = approved.proposal.workspace_inputs(initial) if approved else initial
revision, staged = 0, baseline
sidebar()
heading(state.page, *pages[state.page], choices)
if key and not recorded:
    try:
        revision, staged = plans.inputs(key, approved, baseline)
    except ValueError as error:
        st.warning(str(error))
        if st.button("Reload workspace"):
            st.rerun()
        st.stop()
setup = current_draft(staged)

if recorded:
    badge("Recorded sample / Read-only", "blue")
elif staged and staged.practice:
    badge("Practice workspace", "blue")

if notice := state.pop("workspace_notice", None):
    st.success(notice)
if error := state.pop("workspace_error", None):
    st.error(error)

if state.page == "Schedule":
    if recorded and approved:
        with st.container(border=True, key="panel_recorded"):
            st.subheader(f"Plan #{approved.id} / Recorded agenda")
            agenda(key, approved, baseline, {}, read_only=True)
            with st.expander("Reviewer report"):
                reviewer_report(baseline, approved.proposal)
    elif recorded:
        draft_review(None, key, example, None, initial, baseline, staged, revision, False, original=original)
    else:
        schedule_view(plans, key, initial, baseline, staged, revision, versions, setup)
elif state.page == "Datesheet":
    datesheet_view(plans, key, staged, approved, revision, setup, recorded=recorded)
elif state.page == "Materials & hours":
    materials_view(plans, key, staged, approved, revision, setup, recorded=recorded)
elif state.page == "Topics":
    topics_view(plans, key, staged, approved, revision, setup, recorded=recorded)
elif state.page == "Calendar sync":
    calendar_panel(plans, None if recorded else approved, baseline)
elif state.page == "Practice":
    practice_view(store)
elif state.page == "Evaluation":
    evaluation(store)
