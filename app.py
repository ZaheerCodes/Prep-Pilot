"""PrepPilot desktop dashboard. Run with streamlit run app.py."""
import os
from pathlib import Path

import streamlit as st

from preppilot.plans import Plans
from preppilot.storage import Store
from preppilot.ui.courses import courses_view
from preppilot.ui.dashboard import SCENARIOS, load_recording, practice_view
from preppilot.ui.datesheet import datesheet_view
from preppilot.ui.evaluation import evaluation
from preppilot.ui.layout import badge, heading, navigate, sidebar, workspace_feedback
from preppilot.ui.planning import recorded_schedule, schedule_history, schedule_update_action, schedule_view, setup_ready
from preppilot.ui.reader import topics_priority_view
from preppilot.ui.setup import complete_setup, current_draft, extract_setup
from preppilot.ui.study_hours import study_hours_view

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="PrepPilot", page_icon=":material/flight_takeoff:",
                   layout="wide", initial_sidebar_state="locked")
st.html(ROOT / "preppilot/ui/styles.css")
st.html(ROOT / "preppilot/ui/schedule.css")
st.html(ROOT / "preppilot/ui/datesheet.css")


store = Store(Path(os.getenv("PREPPILOT_DB", ROOT / "data/preppilot.sqlite")))
plans = Plans(store)
choices = store.choices()
state = st.session_state
state.setdefault("page", "Schedule")
state.setdefault("schedule_mode", "default")
state.setdefault("view_revision", 0)
state.setdefault("personal_workspace", next((key for key, label in choices.items()
                                             if not label.startswith("Practice / ")), None))
state.setdefault("workspace", state.personal_workspace)
if state.workspace not in choices and state.workspace not in SCENARIOS:
    state.workspace = None
pages = {
    "Schedule": ("Study schedule", "View study sessions and check in."),
    "Datesheet": ("Datesheet", "Manage the exam file and verify exam dates and times."),
    "Courses": ("Courses", "Manage course outlines, past papers and topics."),
    "Study Hours": ("Study Hours", "Set your usual study hours and adjust them for specific dates."),
    "Topics Priority": ("Topics Priority", "Review calculated priorities for your courses."),
    "Schedule History": ("Schedule History", "View earlier schedules and review outcomes."),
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
    if initial and not initial.practice:
        state.personal_workspace = key
approved = next((row for row in versions if row.status == "approved"), None)
baseline = approved.proposal.workspace_inputs(initial) if approved else initial
revision, staged = 0, baseline
sidebar()
input_screen = state.page in ("Courses",)
if state.page != "Schedule" and not input_screen:
    heading(state.page, *pages[state.page])
if key and not recorded:
    try:
        revision, staged = plans.inputs(key, approved, baseline)
    except ValueError as error:
        st.warning(str(error))
        if st.button("Reload workspace"):
            st.rerun()
        st.stop()
setup = current_draft(staged)
setup_pages = ("Datesheet", "Courses", "Study Hours")
if (state.page in setup_pages and not recorded and not approved
        and state.get("workspace_notice") and setup_ready(staged, setup)):
    navigate("Schedule")
    st.rerun()

if recorded and not input_screen:
    badge("Recorded sample / Read-only", "blue")
elif staged and staged.practice and not input_screen:
    badge("Practice workspace", "blue")

if not input_screen and (state.page != "Schedule" or recorded):
    workspace_feedback()

if state.page == "Schedule":
    with st.container(key="schedule_screen", gap=None):
        if recorded:
            recorded_schedule(key, example, baseline, original)
        else:
            schedule_view(plans, key, baseline, staged, approved, revision, versions, setup)
elif state.page == "Datesheet":
    datesheet_view(plans, key, staged, approved, revision, setup, recorded=recorded)
elif state.page == "Courses":
    courses_view(plans, key, staged, approved, revision, setup, recorded=recorded, baseline=baseline)
elif state.page == "Study Hours":
    study_hours_view(plans, key, staged, approved, revision, setup, recorded=recorded)
elif state.page == "Topics Priority":
    topics_priority_view(staged, setup)
elif state.page == "Schedule History":
    schedule_history(plans, key, initial, versions)
elif state.page == "Practice":
    practice_view(store, recorded or bool(staged and staged.practice))
elif state.page == "Evaluation":
    evaluation(store)

if not recorded and staged is None and state.page in setup_pages:
    extract_setup(setup)
    complete_setup(store, setup)

if approved and not recorded and state.page != "Schedule" and not input_screen:
    schedule_update_action(plans, approved, baseline, staged, revision)
