"""Preview approved events and sync them only on explicit request."""
from datetime import date
import json
import os
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

from preppilot.services.calendar import connect, sync
from preppilot.ui.layout import badge, nav_button


def calendar_panel(plans, approved, work=None):
    root = Path(__file__).resolve().parents[2]
    load_dotenv(root / ".env")
    client_file = Path(os.getenv("GOOGLE_CALENDAR_CLIENT_FILE") or root / "data/calendar-client.json")
    key = approved.workspace if approved else None
    work = work or (plans.active_work(key) if approved else None)
    connected = "calendar_client" in st.session_state
    allowed = bool(approved and not work.practice)
    day = date.today()
    eligible = {session.day for session in approved.proposal.final.draft.sessions
                if session.day >= day} if allowed else set()
    with plans.store.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS calendar_results (
            workspace INTEGER PRIMARY KEY REFERENCES workspaces(id),
            version INTEGER NOT NULL REFERENCES plans(id), day TEXT NOT NULL, totals TEXT NOT NULL
        )""")
        outcome = db.execute("SELECT version,day,totals FROM calendar_results WHERE workspace=?",
                             (key,)).fetchone()

    with st.container(border=True, key="panel_calendar_connection"):
        left, right = st.columns([3.3, 1.3], vertical_alignment="center")
        with left:
            st.subheader("Connection")
            st.caption("Primary Google calendar")
            badge("Connected" if connected else "Not connected", "green" if connected else "grey")
        if connected and right.button("Disconnect Calendar", key="calendar_disconnect"):
            st.session_state.pop("calendar_client").close()
            st.rerun()
        if not connected and right.button("Connect Google Calendar", key="calendar_connect",
                                          disabled=not allowed or not client_file.is_file()):
            with st.spinner("Finish signing in to Google in your browser."):
                try:
                    st.session_state.calendar_client = connect(client_file)
                except Exception:
                    st.error("Could not sign in. Check the Desktop OAuth client and try again.")
                else:
                    st.rerun()
        if allowed and not connected and not client_file.is_file():
            st.caption("Google OAuth is not configured. Save a Desktop client JSON to data/calendar-client.json.")

    with st.container(border=True, key="panel_calendar_scope"):
        st.subheader("Sync scope")
        scope, link = st.columns([3.3, 1.3], vertical_alignment="center")
        with scope:
            if allowed:
                st.write(f"**Plan #{approved.id} / {len(eligible)} upcoming study days**")
                st.caption("One all-day event and reminder per study day. Sync updates events for this workspace and removes obsolete upcoming entries.")
            else:
                st.caption("Approve a personal plan to sync study days with Google Calendar.")
        with link:
            nav_button("Review in Schedule", "Schedule", "upcoming", key="calendar_schedule",
                       disabled=not allowed)

    with st.container(border=True, key="panel_calendar_result"):
        st.subheader("Last result")
        if outcome:
            version, when, totals = outcome
            st.write(f"Plan #{version} / {when} / " + ", ".join(f"{count} {name}" for name, count in json.loads(totals).items()))
            if approved and approved.id != version:
                st.caption("The current approved version is ready to sync.")
        else:
            st.caption("No completed sync for this workspace.")

    with st.container(border=True, key="panel_calendar_action"):
        note, action = st.columns([4, 1.5], vertical_alignment="center")
        note.caption("Sync reconciles upcoming PrepPilot events for this workspace.")
        if action.button("Sync approved plan", key=f"sync_{approved.id if approved else 'empty'}",
                         type="primary", disabled=not allowed or not connected):
            try:
                totals = sync(st.session_state.calendar_client, plans, key, approved.id, day)
                with plans.store.connection() as db:
                    db.execute("""INSERT INTO calendar_results VALUES (?, ?, ?, ?)
                                  ON CONFLICT(workspace) DO UPDATE SET
                                  version=excluded.version,day=excluded.day,totals=excluded.totals
                                  WHERE excluded.version >= calendar_results.version""",
                               (key, approved.id, str(day), json.dumps(totals)))
                st.rerun()
            except Exception:
                st.error("Sync interrupted. Check Calendar access and retry to reconcile changes.")
