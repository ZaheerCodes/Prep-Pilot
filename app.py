"""PrepPilot browser entry point. Run with streamlit run app.py."""
import os
from datetime import date
from pathlib import Path

import streamlit as st

from preppilot.models import RankingRequest
from preppilot.practice import practice_draft
from preppilot.agents.priority import rank_topics
from preppilot.ui.reader import document_reader
from preppilot.storage import Store, Workspace
from preppilot.plans import Plans
from preppilot.ui.planning import planner, recorded_plans
from preppilot.ui import screens
from preppilot.ui.setup import setup_form
from preppilot.ui.evaluation import evaluation

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="PrepPilot", page_icon=":material/flight_takeoff:", layout="wide")
st.html(ROOT / "preppilot/ui/styles.css")
st.html('<div class="mast"><strong>PrepPilot</strong><span>Revision planner &nbsp; &middot; &nbsp; v1</span></div>')

store = Store(Path(os.getenv("PREPPILOT_DB", ROOT / "data/preppilot.sqlite")))


def open_practice():
    st.session_state.workspace = practice_draft(store, date.today())
    st.session_state.navigation = "Saved work"


setup_tab, saved_tab, demo_tab, eval_tab = st.tabs(
    ["Setup", "Saved work", "Try sample data", "Evaluation"], key="navigation", on_change="rerun"
)
with setup_tab:
    flow = document_reader(setup_form(open_practice))
    if flow and flow.ranking:
        key = store.save(Workspace.from_flow(flow))
        if st.session_state.get("last_confirmed") != key:
            st.session_state.workspace = key
            st.session_state.last_confirmed = key
        st.success(f"Saved locally as #{key}. Open Saved work to generate your plan.")
        screens.priorities(flow.ranking)
        screens.edit_hours(flow)
        st.download_button("Download verified inputs", flow.verified.model_dump_json(indent=2),
                           file_name="verified.json", mime="application/json")

with saved_tab:
    choices = store.choices()
    if not choices:
        st.info("Confirm topics in Setup to save your first workspace on this computer.")
    else:
        key = st.selectbox("Saved setup", list(choices), key="workspace", format_func=lambda k: f"#{k} / {choices[k]}")
        saved = Plans(store).active_work(key)
        if saved.practice:
            st.info("Practice plan for today. Approval and check-ins are local. "
                    "Generating another plan or requesting edits uses Gemini. Calendar sync is off.")
        st.caption(f"{saved.usual_hours:g} hours per day / {len(saved.overrides)} date changes")
        with st.expander("View saved priorities"):
            screens.priorities(sorted(saved.ranking, key=lambda row: -row.priority))
        planner(store, key)

with demo_tab:
    if "request" not in st.session_state:
        sample = ROOT / "examples/verified.json"
        st.session_state.request = RankingRequest.model_validate_json(sample.read_bytes())
    request = st.session_state.request
    st.caption(f"Sample data for {request.as_of:%d %b %Y}. Your uploads are separate.")
    if "screen" not in st.session_state or st.session_state.pop("show_results", False):
        st.session_state.screen = "Topic priorities"
    page = st.radio(
        "Planner", ["Check data", "Topic priorities", "Recorded plans"], index=None,
        horizontal=True, label_visibility="collapsed", key="screen",
    )
    if page == "Check data":
        screens.check_data(request)
    elif page == "Recorded plans":
        recorded_plans()
    else:
        screens.priorities(rank_topics(request))

with eval_tab:
    evaluation(store)
