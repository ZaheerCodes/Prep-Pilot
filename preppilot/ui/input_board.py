"""Streamlit bridge for interactive setup screens and their schedule decisions."""
from base64 import b64decode
from pathlib import Path

import streamlit as st
from streamlit.components.v2 import component

from preppilot.ui.planning import resolve_changes, update_blockers, update_failure_message
from preppilot.ui.schedule_board import UPDATE_DIALOG_JS, _change_details, schedule_report
from preppilot.ui.schedule_updates import schedule_changes

UI = Path(__file__).parent
ASSETS = UI / "inputs"


def input_component(name, *modules):
    def source(file):
        return file.read_text(encoding="utf-8")

    files = ("shared", *modules, name)
    artwork = "".join(source(ASSETS / f"{part}.svg") for part in files if (ASSETS / f"{part}.svg").exists())
    return component(
        f"preppilot_{name}",
        html=source(UI / "schedule/artwork.svg") + artwork + '<div id="input-page"></div>',
        css="\n".join(source((UI if part == name else ASSETS) / f"{part}.css") for part in files),
        js=UPDATE_DIALOG_JS + "\n" + "\n".join(source(ASSETS / f"{part}.js") for part in files),
    )


def queue_files(draft, slot, files, extensions, *, multiple=False):
    """Pass browser selections through the same document reader as existing uploads."""
    if not files or (not multiple and len(files) != 1):
        raise ValueError("Choose a file to upload.")
    queue = []
    for item in files:
        name = item["name"]
        if Path(name).suffix.lower().lstrip(".") not in extensions:
            raise ValueError("Choose a supported file type.")
        queue.append((name, b64decode(item["content"], validate=True)))
    draft.queued[slot] = queue


def file_details(item):
    return {"name": item.name, "text": item.text, "error": item.error} if item else None


class InputBoard:
    """Accept each action once and bind it to the inputs shown to the student."""

    def __init__(self, name, plans, key, work, active, revision, baseline, recorded):
        state = st.session_state
        self.key = f"{name}_board:{key}"
        self.locked = recorded or bool(work and work.practice)
        self.version = (active.id if active else None, revision)
        self.missed = plans.pending_misses(active.id) if active and not self.locked else ()
        changes = schedule_changes(baseline, work, self.missed) if active and not self.locked else []
        self.data = {
            "key": self.key, "viewRevision": state.view_revision, "locked": self.locked, "failure": "",
            "changes": list(_change_details(changes, work)),
            "clear": bool(active and work.pending_courses == ()),
            "blockers": update_blockers(work) if active else [],
        }
        self.event = {}
        pending = state.pop(self.key + ":pending", None)
        if not pending or self.locked:
            return
        version, missed, event = pending
        if version != self.version or (event.get("decision") and missed != self.missed):
            self.error("The schedule changed. Check the latest details and try again.")
            return
        decision = event.get("decision")
        if not decision:
            self.event = event
        elif changes and decision in ("discard", "apply"):
            proposal, message = resolve_changes(plans, active, baseline, work, revision, missed, decision)
            state.schedule_update_failure = (key, active.id, revision, missed), schedule_report(work, proposal, message)
            self.data["failure"] = update_failure_message(work, proposal, message)

    def error(self, message):
        st.session_state.workspace_error = message

    def render(self, view, **payload):
        key, version, missed = self.key, self.version, self.missed

        def receive():
            event = st.session_state[key].get("event")
            if isinstance(event, dict):
                # Acknowledge even unchanged saves so Streamlit redraws the busy component.
                st.session_state.view_revision += 1
                st.session_state[key + ":pending"] = (version, missed, event)

        st.html(ASSETS / "shell.css")
        with st.container(key="input_screen", gap=None):
            view(key=key, on_event_change=receive, data={
                **self.data, **payload, "notice": st.session_state.pop("workspace_notice", ""),
                "error": st.session_state.pop("workspace_error", ""),
            })
