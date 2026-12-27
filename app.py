"""PrepPilot browser entry point. Run with streamlit run app.py."""
from pathlib import Path

import streamlit as st

from preppilot.models import RankingRequest
from preppilot.services.documents import extract_sources
from preppilot.ui import screens
from preppilot.ui.setup import setup_form

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="PrepPilot", page_icon=":material/flight_takeoff:", layout="wide")
st.html(ROOT / "preppilot/ui/styles.css")
st.html('<div class="mast"><strong>PrepPilot</strong><span>Exam revision</span></div>')

setup_tab, demo_tab = st.tabs(["Setup", "Try sample data"])
with setup_tab:
    setup = setup_form()
    if setup:
        try:
            with st.spinner("Reading files locally..."):
                sources = extract_sources(setup)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state.setup = setup
            st.session_state.sources = sources
            st.success(f"Read {len(sources)} files. Review the extracted text below.")
            for source in sources:
                with st.expander(f"{source.course or 'Datesheet'} / {source.name}"):
                    st.text(source.text)

with demo_tab:
    if "request" not in st.session_state:
        sample = ROOT / "examples/verified.json"
        st.session_state.request = RankingRequest.model_validate_json(sample.read_bytes())
    request = st.session_state.request
    st.caption(f"Sample data for {request.as_of:%d %b %Y}. Your uploads are separate.")
    if "screen" not in st.session_state or st.session_state.pop("show_results", False):
        st.session_state.screen = "Topic priorities"
    page = st.radio(
        "Planner", ["Check data", "Topic priorities"], index=None,
        horizontal=True, label_visibility="collapsed", key="screen",
    )
    if page == "Check data":
        screens.check_data(request)
    else:
        screens.priorities(request)
