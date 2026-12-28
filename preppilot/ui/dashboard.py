"""Entry points for the editable practice schedule and read-only recordings."""
from datetime import date
import json
from pathlib import Path

import streamlit as st

from preppilot.agents.scheduler import Draft
from preppilot.plans import Version
from preppilot.practice import practice_draft
from preppilot.storage import Workspace
from preppilot.ui.layout import select_workspace
from preppilot.workflow.planning import Proposal

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = {
    "recorded:original": ("Original TC001", "Early availability shortfall", "Open failed review"),
    "recorded:extra-hour": ("One extra hour", "Passing schedule", "Open approved agenda"),
    "recorded:replan": ("Missed study", "Completed-work preservation", "Open replacement diff"),
}


def load_recording(key):
    scenario = key.split(":", 1)[1]
    data = json.loads((ROOT / "examples" / f"TC001-{scenario}.json").read_bytes())
    proposal = Proposal.model_validate(data["proposal"])
    if proposal.change:
        work = proposal.change.work
        original = Draft.model_validate(data["original"])
        number = proposal.change.base + 1
    else:
        work = Workspace.model_validate(dict(data["workspace"], steps=[]))
        original = None
        number = 1
    version = Version(id=number, workspace=0, proposal=proposal, comment="Recorded example",
                      status="approved" if scenario == "extra-hour" else "draft")
    return work, version, original


def practice_view(store, return_to_setup):
    with st.container(border=True, key="panel_practice_checkin"):
        st.subheader("Try a check-in")
        st.caption("Open a separate practice schedule dated for today and mark a session.")
        if st.button("Open practice schedule", key="open_practice", type="primary"):
            try:
                key = practice_draft(store, date.today())
            except ValueError as error:
                st.error(str(error))
            else:
                select_workspace(key)
                st.rerun()
    with st.container(border=True, key="panel_practice_sample"):
        st.subheader("Recorded scenarios")
        for key, (title, description, label) in SCENARIOS.items():
            name, detail, action = st.columns([1.4, 2.1, 1.65], vertical_alignment="center")
            name.write(f"**{title}**")
            detail.caption(description)
            action.button(label, key=key, on_click=select_workspace, args=(key,))
    if return_to_setup:
        st.button("Return to my setup", key="practice_return", on_click=select_workspace,
                  args=(st.session_state.personal_workspace,))
