"""Daily check-in for an approved plan."""
from datetime import date

import streamlit as st

from preppilot.agents.progress import description
from preppilot.plans import Plans, Version
from preppilot.storage import Workspace


def today_view(plans: Plans, work: Workspace, approved: Version):
    st.header("Today")
    day = st.date_input("Study day", value=date.today(), key=f"today_{approved.id}")
    draft = approved.proposal.final.draft
    blocks = [s for s in draft.sessions if s.day == day]
    statuses = plans.progress(approved.id)
    done = [s for s in blocks if statuses.get(s) == "Studied"]
    if not blocks:
        st.info("No study sessions scheduled for this date.")
    else:
        st.write(f"**{len(done)} of {len(blocks)} sessions studied** / "
                 f"{sum(s.hours for s in done):g} of {sum(s.hours for s in blocks):g} hours")
    for i, block in enumerate(blocks):
        with st.container(border=True):
            info, yes, no = st.columns([3, 1, 1])
            info.text(description(work, block))
            info.caption(f"{block.hours:g} h / {statuses.get(block, 'Pending')}")
            for column, status in [(yes, "Studied"), (no, "Not studied")]:
                if column.button(status, key=f"{approved.id}_{day}_{i}_{status}",
                                 disabled=day > date.today() or statuses.get(block) == status):
                    try:
                        plans.mark(approved.id, block, status, date.today())
                    except ValueError as error:
                        st.error(str(error))
                        return
                    st.rerun()
    missed = [s for s, status in statuses.items() if status == "Not studied"]
    if missed:
        st.warning(f"{len(missed)} missed session(s) need re-planning.")
