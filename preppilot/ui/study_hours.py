"""Daily study availability and date-specific overrides."""
from datetime import date
from uuid import uuid4

import streamlit as st
from pydantic import TypeAdapter

from preppilot.setup import DailyHours
from preppilot.ui.input_board import InputBoard, input_component
from preppilot.ui.layout import describe_error

_availability = input_component("study_hours", "calendar")
_daily = TypeAdapter(DailyHours)


def read_availability(event, start, saved):
    if event.get("hours") is None:
        raise ValueError("Enter your usual study hours.")
    hours = _daily.validate_python(event["hours"])
    # Past overrides are hidden in the editor, but still belong to saved history.
    overrides = {day: amount for day, amount in saved.items() if day < start}
    for item in event["days"]:
        day = date.fromisoformat(item["day"])
        if day < start:
            raise ValueError("Choose a date on or after the first available study day.")
        if day in overrides:
            raise ValueError("Choose a different date. Each date can appear only once.")
        overrides[day] = _daily.validate_python(item["hours"])
    return hours, overrides


def study_hours_view(plans, key, work, approved, revision, draft, *, recorded=False, baseline=None):
    board = InputBoard("study_hours", plans, key, work, approved, revision, baseline, recorded)
    start = max(draft.day, date.today()) if approved and not recorded else draft.day
    hours, overrides = draft.saved_availability or (None, {})
    # A separate draft per session and input revision keeps edits local until Save.
    token = st.session_state.setdefault("hours_session", uuid4().hex)
    if board.event.get("action") == "save":
        try:
            updated_hours, days = read_availability(board.event, start, overrides)
            if work and (updated_hours, days) != (work.usual_hours, work.overrides):
                updated = work.model_copy(update={"usual_hours": updated_hours, "overrides": days})
                plans.save_inputs(key, approved.id if approved else None, revision, updated)
        except ValueError as error:
            board.error(describe_error(error))
        else:
            draft.saved_availability = updated_hours, days
            st.session_state.workspace_notice = "Study hours saved."
            st.rerun()

    board.render(
        _availability, today=(draft.day if recorded else date.today()).isoformat(),
        start=start.isoformat(), hours=hours, draftKey=f"{token}:{key}", version=list(board.version),
        days=[{"day": day.isoformat(), "hours": value}
              for day, value in sorted(overrides.items()) if day >= start],
    )
