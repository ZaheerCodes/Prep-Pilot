"""Calendar is an explicit action, separate from local approval."""
from datetime import date
import os
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

from preppilot.services.calendar import connect, events_for, sync


def calendar_panel(plans, approved):
    root = Path(__file__).resolve().parents[2]
    load_dotenv(root / ".env")
    client_file = Path(os.getenv("GOOGLE_CALENDAR_CLIENT_FILE") or root / "data/calendar-client.json")
    key = approved.workspace
    with st.expander("Google Calendar"):
        day = date.today()
        _, events = events_for(plans, key, approved.id, day)
        st.write(f"Approved plan #{approved.id} / {len(events)} study days from today")
        st.caption("Sync adds or updates one all-day event per study day on your primary calendar. "
                   "It removes obsolete future PrepPilot events for this setup. Each event has "
                   "one start-of-day reminder with the topics.")
        for event in events.values():
            st.text(f"{event['start']['date']} / {event['summary']}")
        if not client_file.is_file():
            st.info("To connect, enable Google Calendar API and save your Desktop OAuth client "
                    "JSON as data/calendar-client.json. Keep it out of Git.")
            return
        if "calendar_client" not in st.session_state:
            if st.button("Connect Google Calendar"):
                try:
                    st.session_state.calendar_client = connect(client_file)
                except Exception:
                    st.error("Could not sign in. Check the Desktop OAuth client and try again.")
                    return
                st.rerun()
        else:
            if st.button("Sync approved plan", key=f"sync_{approved.id}"):
                try:
                    totals = sync(st.session_state.calendar_client, plans, key, approved.id, day)
                    st.success(" / ".join(f"{value} {name}" for name, value in totals.items()))
                except Exception:
                    st.error("Sync interrupted. Check Calendar access and retry to reconcile changes.")
            if st.button("Disconnect Calendar"):
                st.session_state.pop("calendar_client").close()
                st.rerun()
